import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import ts from "typescript";

const testDir = dirname(fileURLToPath(import.meta.url));
const pagesDir = join(testDir, "..");
const srcDir = join(testDir, "..", "..");

function readPageSource(fileName) {
  return readFileSync(join(pagesDir, fileName), "utf8");
}

function readSource(relativePath) {
  return readFileSync(join(srcDir, relativePath), "utf8");
}

async function loadTypeScriptPolicy(relativePath) {
  const source = readSource(relativePath);
  const output = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022
    },
    fileName: relativePath
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(output).toString("base64")}`);
}

const pendingObjectivePolicy = await loadTypeScriptPolicy(
  "state/pendingInvestigationObjective.ts"
);
const objectivePrefillPolicy = await loadTypeScriptPolicy(
  "state/investigationObjectivePrefill.ts"
);
const beginnerInvestigationPolicy = await loadTypeScriptPolicy(
  "components/beginnerInvestigationState.ts"
);
const investigationNextStepPolicy = await loadTypeScriptPolicy(
  "components/investigationNextStep.ts"
);
const actionPolicyPresentationPolicy = await loadTypeScriptPolicy(
  "components/actionPolicyPresentation.ts"
);
const recoveryPresentationPolicy = await loadTypeScriptPolicy(
  "components/recoveryPresentation.ts"
);
const beginnerTurnPresentationPolicy = await loadTypeScriptPolicy(
  "components/beginnerTurnPresentation.ts"
);
const beginnerEvidenceResultPolicy = await loadTypeScriptPolicy(
  "components/beginnerEvidenceResult.ts"
);
const beginnerBlockerContinuationPolicy = await loadTypeScriptPolicy(
  "components/beginnerBlockerContinuation.ts"
);

function rgbFromHex(hex) {
  const value = hex.replace("#", "");
  return [0, 2, 4].map((offset) => Number.parseInt(value.slice(offset, offset + 2), 16) / 255);
}

function compositeRgb(foreground, background, alpha) {
  return foreground.map(
    (channel, index) => alpha * channel + (1 - alpha) * background[index]
  );
}

function relativeLuminance(rgb) {
  const [red, green, blue] = rgb.map((channel) =>
    channel <= 0.04045
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4
  );
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrastRatio(foreground, background) {
  const lighter = Math.max(
    relativeLuminance(foreground),
    relativeLuminance(background)
  );
  const darker = Math.min(
    relativeLuminance(foreground),
    relativeLuminance(background)
  );
  return (lighter + 0.05) / (darker + 0.05);
}

test("Dashboard TaskList keeps TaskActions state keyed by task_id", () => {
  const source = readPageSource("Dashboard.tsx");
  const taskListSource = source.match(/function TaskList\([\s\S]*?\r?\n}\r?\n\r?\nfunction CreateTaskButton/)?.[0] ?? "";

  assert.match(taskListSource, /rowKey=\{\(task\)\s*=>\s*task\.task_id\}/);
});

test("AiProgress clears saved artifact path when case context changes", () => {
  const source = readPageSource("AiProgress.tsx");
  const effectSource = source.match(/useEffect\(\(\) => \{[\s\S]*?\}, \[caseId, latestProgressNote\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSavedRelPath\(""\)/);
});

test("API client exposes runtime Settings active-case contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /active_case_id:\s*string \| null/);
  assert.match(source, /available_cases:\s*RuntimeAvailableCase\[\]/);
  assert.match(source, /recent_case_ids:\s*string\[\]/);
  assert.match(source, /warnings:\s*string\[\]/);
  assert.match(source, /cases_root_abs:\s*string/);
  assert.match(source, /export async function setActiveCase/);
  assert.match(source, /method:\s*"PUT"/);
  assert.match(source, /\/api\/settings\/active-case/);
});

test("API client exposes System Readiness contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /interface SystemReadinessResponse/);
  assert.match(source, /interface SystemReadinessCheck/);
  assert.match(source, /interface SystemReadinessGuidance/);
  assert.match(source, /operator_guidance:\s*SystemReadinessGuidance\[\]/);
  assert.match(source, /action_policy:\s*\{/);
  assert.match(source, /commercial_5a_enabled:\s*boolean/);
  assert.match(source, /export async function getSystemReadiness/);
  assert.match(source, /\/api\/system\/readiness/);
});

test("API client exposes strict Case create and bootstrap authority contracts", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /interface CreateCaseRequest/);
  assert.match(source, /interface CaseBootstrapResponse/);
  assert.match(source, /schema_version:\s*"traceusb\.case_bootstrap\.v1"/);
  assert.match(source, /authorization_confirmed:\s*true/);
  assert.match(source, /creates_confirmed_fact:\s*boolean/);
  assert.match(source, /export async function createCase/);
  assert.match(source, /export async function getCaseBootstrap/);
  assert.match(source, /export async function completeCaseBootstrap/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/bootstrap/);
});

test("CaseContext initializes an explicit Active Case or a safe empty state", () => {
  const source = readSource("state/CaseContext.tsx");

  assert.match(source, /getSettings/);
  assert.match(source, /useState\(""\)/);
  assert.match(source, /hasActiveCase:\s*caseId\.length > 0/);
  assert.match(source, /caseContextLoading/);
  assert.match(source, /caseContextError/);
  assert.match(source, /refreshRuntimeSettings/);
  assert.match(source, /availableCases/);
  assert.match(source, /payload\.active_case_id/);
  assert.match(source, /const nextCaseId = payload\.active_case_id \?\? ""/);
  assert.match(source, /setCaseIdState\(nextCaseId\)/);
  assert.match(source, /getCaseBootstrap/);
  assert.match(source, /caseBootstrapLoading/);
  assert.match(source, /caseBootstrapError/);
});

test("CaseContext guards Settings and bootstrap refresh against stale requests and unmount", () => {
  const source = readSource("state/CaseContext.tsx");

  assert.match(source, /useRef/);
  assert.match(source, /caseProviderMountedRef/);
  assert.match(source, /caseIdRef/);
  assert.match(source, /if \(normalizedCaseId === caseIdRef\.current\) \{\s*return;/);
  assert.match(source, /runtimeSettingsRequestRef/);
  assert.match(source, /caseBootstrapRequestRef/);
  assert.match(source, /const requestId = \+\+runtimeSettingsRequestRef\.current/);
  assert.match(source, /const requestId = \+\+caseBootstrapRequestRef\.current/);
  assert.match(source, /if \(!caseProviderMountedRef\.current \|\| requestId !== runtimeSettingsRequestRef\.current\) \{\s*return;\s*\}/);
  assert.match(source, /requestId !== caseBootstrapRequestRef\.current/);
  assert.match(source, /nextCaseId !== caseIdRef\.current/);
  assert.match(source, /targetCaseId !== caseIdRef\.current/);
  assert.match(source, /return \(\) => \{\s*caseProviderMountedRef\.current = false;\s*runtimeSettingsRequestRef\.current \+= 1;\s*caseBootstrapRequestRef\.current \+= 1;\s*\}/);
});

test("CaseContext does not let pending Settings overwrite newer local case selection", () => {
  const source = readSource("state/CaseContext.tsx");

  assert.match(source, /localCaseVersionRef/);
  assert.match(source, /localCaseVersionRef\.current \+= 1/);
  assert.match(source, /setCaseIdState\(normalizedCaseId\)/);
  assert.match(source, /const localCaseVersion = localCaseVersionRef\.current/);
  assert.match(source, /if \(localCaseVersion === localCaseVersionRef\.current\)/);
  assert.match(source, /const nextCaseId = payload\.active_case_id \?\? ""/);
});

test("First-Run UI fail-closes until Active Case bootstrap authority is complete", () => {
  const appSource = readSource("App.tsx");
  const firstRunSource = readSource("components/FirstRunExperience.tsx");
  const scenarioSource = readPageSource("ScenarioImport.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.match(appSource, /workspaceLoading \?/);
  assert.match(appSource, /bootstrapCompleted \?/);
  assert.match(appSource, /caseBootstrap\?\.case_id === caseId/);
  assert.match(appSource, /caseBootstrap\.status === "completed"/);
  assert.match(appSource, /<FirstRunExperience \/>/);
  assert.match(appSource, /<ScenarioImport \/>/);
  assert.match(appSource, /activeWorkspace === "log-import" && hasActiveCase/);
  assert.match(appSource, /<Settings \/>/);
  assert.match(firstRunSource, /openWorkspace\("scenario-import"\)/);
  assert.match(firstRunSource, /openWorkspace\("settings"\)/);
  assert.match(firstRunSource, /openWorkspace\("log-import"\)/);
  assert.match(firstRunSource, /caseContextError/);
  assert.match(firstRunSource, /refreshRuntimeSettings/);
  assert.match(firstRunSource, /await createCase/);
  assert.match(firstRunSource, /await setActiveCase/);
  assert.match(firstRunSource, /await completeCaseBootstrap/);
  assert.match(firstRunSource, /setPendingInvestigationObjective/);
  assert.match(firstRunSource, /setPendingInvestigationObjective\(\s*targetCaseId,/);
  assert.match(firstRunSource, /firstRun\.authorization\.caseChanged/);
  assert.match(firstRunSource, /authorization_confirmed:\s*true/);
  assert.match(firstRunSource, /getSystemReadiness/);
  assert.match(layoutSource, /getAvailableWorkspaceIds/);
  assert.match(layoutSource, /bootstrapCompleted/);
  assert.match(scenarioSource, /await setActiveCase\(payload\.case\.case_id\)/);
  assert.match(scenarioSource, /await refreshRuntimeSettings\(\)/);
  assert.match(catalogSource, /"firstRun\.title": "从可信案件开始/);
  assert.match(catalogSource, /"firstRun\.titleActive": "当前案件已就绪/);
  assert.match(catalogSource, /"firstRun\.descriptionAvailable":/);
  assert.match(catalogSource, /"firstRun\.descriptionActive":/);
  assert.match(catalogSource, /"firstRun\.titleRecovery":/);
  assert.match(catalogSource, /"firstRun\.descriptionRecovery":/);
  assert.match(catalogSource, /"firstRun\.title": "Start with a trusted case/);
  assert.match(catalogSource, /"firstRun\.titleActive": "The current Case is ready/);
  assert.match(catalogSource, /"firstRun\.descriptionAvailable":/);
  assert.match(catalogSource, /"firstRun\.descriptionActive":/);
  assert.match(firstRunSource, /const caseAuthorityUnavailable = Boolean\(caseContextError\)/);
  assert.match(firstRunSource, /caseAuthorityUnavailable \|\| !selectedCaseId/);
  assert.match(firstRunSource, /firstRun\.case\.actionsDisabled/);
  assert.match(catalogSource, /"firstRun\.authorization\.enterConsole": "确认授权并开始调查"/);
  assert.match(catalogSource, /"firstRun\.authorization\.enterConsole": "Confirm and start investigating"/);
  assert.doesNotMatch(firstRunSource, /[\u3400-\u9fff]/);
});

test("AI Console recovers bootstrap objective without overwriting history or input", () => {
  const source = readSource("pages/AIInvestigationConsole.tsx");

  assert.match(source, /caseBootstrap/);
  assert.match(source, /objectivePrefillCaseRef/);
  assert.match(source, /const \[historyLoading, setHistoryLoading\] = useState\(true\)/);
  assert.match(source, /historyLoading/);
  assert.match(source, /historyError/);
  assert.match(source, /status === "completed"/);
  assert.match(source, /result_status === "available"/);
  assert.match(source, /getComposerDraft\(caseId\)/);
  assert.match(source, /setComposerDraft\(caseId, input\)/);
  assert.match(source, /investigation_objective/);
  assert.match(source, /deriveInvestigationObjectivePrefill/);
  assert.match(source, /pendingObjective:\s*pendingInvestigationObjective/);
  assert.match(source, /clearPendingInvestigationObjective\(caseId\)/);
  assert.match(source, /investigationObjective=\{durableInvestigationObjective\}/);
});

test("mobile overflow containment keeps Log Import tabs local and Notebook inputs fluid", () => {
  const logImportSource = readPageSource("LogImport.tsx");
  const notebookSource = readPageSource("InvestigationNotebook.tsx");
  const styles = readSource("styles.css");

  assert.match(logImportSource, /className="log-import-tabs"/);
  assert.match(notebookSource, /investigation-notebook-content/);
  assert.match(styles, /\.first-run-hero\s*\{[\s\S]*?min-width:\s*0;/);
  assert.match(styles, /\.first-run-copy\s*\{[\s\S]*?min-width:\s*0;/);
  assert.match(styles, /\.log-import-tabs \.ant-tabs-nav\s*\{[\s\S]*?overflow-x:\s*auto;/);
  assert.match(styles, /\.log-import-tabs \.ant-tabs-nav-list\s*\{[\s\S]*?min-width:\s*max-content;/);
  assert.match(styles, /\.investigation-notebook-content \.ant-input\s*\{[\s\S]*?width:\s*min\(420px, 100%\) !important;/);
  assert.doesNotMatch(styles, /(?:html|body)\s*\{[^}]*overflow-x:\s*hidden/);
});

test("Settings page exposes Active Case controls without secret input", () => {
  const source = readPageSource("Settings.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const presentation = readSource("i18n/runtimeSettingsPresentation.ts");

  assert.match(source, /useCaseContext/);
  assert.match(source, /setActiveCase/);
  assert.match(source, /settings\.saveActiveCase/);
  assert.match(catalog, /"settings\.saveActiveCase": "保存 Active Case"/);
  assert.match(source, /available_cases/);
  assert.match(source, /<Select/);
  assert.doesNotMatch(source, /MiniMax_API_KEY/);
  assert.doesNotMatch(source, /name=["']minimax/i);
  assert.match(source, /localizedRuntimeSettingsWarning\(warning, t\)/);
  assert.match(presentation, /settings\.runtimeWarningNoCases/);
  assert.match(presentation, /settings\.runtimeWarningMissingActiveCase/);
  assert.match(
    catalog,
    /"settings\.runtimeWarningNoCases":\s*"当前 TRACEUSB_HOME\/cases/
  );
  assert.match(
    catalog,
    /"settings\.runtimeWarningNoCases":\s*"No readable case exists/
  );
  assert.doesNotMatch(presentation, /[\u3400-\u9fff]/);
});

test("Settings guards async requests against stale updates and unmount", () => {
  const source = readPageSource("Settings.tsx");

  assert.match(source, /useRef/);
  assert.match(source, /settingsMountedRef/);
  assert.match(source, /settingsRequestRef/);
  assert.match(source, /readinessRequestRef/);
  assert.match(source, /const requestId = \+\+settingsRequestRef\.current/);
  assert.match(source, /if \(!settingsMountedRef\.current \|\| requestId !== settingsRequestRef\.current\) \{\s*return;\s*\}/);
  assert.match(source, /settingsMountedRef\.current = true/);
  assert.match(source, /return \(\) => \{\s*settingsMountedRef\.current = false;\s*settingsRequestRef\.current \+= 1;\s*readinessRequestRef\.current \+= 1;\s*\}/);
});

test("Settings only enables Active Case save for available cases", () => {
  const source = readPageSource("Settings.tsx");

  assert.match(source, /const selectedCaseAvailable =\s*settings !== null &&\s*settings\.available_cases\.some\(\(item\) => item\.case_id === selectedCaseId\)/);
  assert.match(source, /disabled=\{!selectedCaseAvailable\}/);
});

test("Settings disables refresh while Active Case save is in flight", () => {
  const source = readPageSource("Settings.tsx");
  const refreshButtonSource =
    source.match(/<Button\s+icon=\{<ReloadOutlined \/>\}[\s\S]*?>/)?.[0] ?? "";

  assert.match(refreshButtonSource, /disabled=\{saving\}/);
});

test("Settings load does not overwrite local CaseContext before save", () => {
  const source = readPageSource("Settings.tsx");
  const applySettingsPayloadSource =
    source.match(/const applySettingsPayload = \(payload: RuntimeSettings\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";
  const saveActiveCaseSource =
    source.match(/const saveActiveCase = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.doesNotMatch(applySettingsPayloadSource, /setCaseId\(/);
  assert.match(saveActiveCaseSource, /setCaseId\(payload\.active_case_id\)/);
});

test("API client exposes Agent Loop context contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface AgentLoopContextArtifact/);
  assert.match(source, /export interface AgentLoopContextPacket/);
  assert.match(source, /export interface AgentLoopContextListResponse/);
  assert.match(source, /context_packet\?:\s*AgentLoopContextArtifact/);
  assert.match(source, /export async function listAgentLoopContexts/);
  assert.match(source, /export async function getAgentLoopContext/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/ai\/contexts/);
});

test("CommandCenter renders AI context review workbench", () => {
  const source = readPageSource("CommandCenter.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /listAgentLoopContexts/);
  assert.match(source, /command\.contextWorkbench/);
  assert.match(catalog, /AI rationale \/ next_steps 属于 advisory/);
  assert.match(source, /ai\.context\.saved/);
  assert.match(source, /context_id/);
  assert.match(source, /stdout_rel_path/);
  assert.match(source, /stderr_rel_path/);
});

test("API client exposes Investigation Notebook contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseNotebookResponse/);
  assert.match(source, /export interface AdvisoryTaskDraft/);
  assert.match(source, /export interface WorkflowGuidance/);
  assert.match(source, /export interface OperatorChecklist/);
  assert.match(source, /export interface OperatorChecklistStage/);
  assert.match(source, /recommended_next_actions:\s*WorkflowGuidanceAction\[\]/);
  assert.match(source, /stages:\s*OperatorChecklistStage\[\]/);
  assert.match(source, /requires_explicit_operator_action:\s*boolean/);
  assert.match(source, /requires_operator_check:\s*boolean/);
  assert.match(source, /target_section:\s*string/);
  assert.match(source, /target_label:\s*string/);
  assert.match(source, /target_panel\?:\s*string/);
  assert.match(source, /requires_explicit_create:\s*boolean/);
  assert.match(source, /operator_checklist:\s*OperatorChecklist/);
  assert.match(source, /export async function getCaseNotebook/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/notebook/);
});

test("API client exposes Artifact Viewer contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface ArtifactViewRequest/);
  assert.match(source, /export interface ArtifactViewResponse/);
  assert.match(source, /export async function getCaseArtifact/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/artifacts\/view/);
});

test("API client exposes Customer Request Pack contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CustomerRequestPackItem/);
  assert.match(source, /confirmed_fact:\s*boolean/);
  assert.match(source, /export interface CustomerRequestPackResponse/);
  assert.match(source, /export async function saveCustomerRequestPack/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/reports\/request-pack/);
});

test("ArtifactViewerDrawer renders bounded read controls and metadata", () => {
  const source = readSource("components/ArtifactViewerDrawer.tsx");

  assert.match(source, /artifact\.title/);
  assert.match(source, /artifact\.open/);
  assert.match(source, /artifact\.loadNext/);
  assert.match(source, /artifact\.binary/);
  assert.match(source, /content_text/);
  assert.match(source, /side_effects/);
  assert.match(source, /ref_type/);
  assert.match(source, /artifact/);
});

test("App mounts InvestigationNotebook section", () => {
  const source = readSource("App.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");

  assert.match(source, /import InvestigationNotebook from "\.\/pages\/InvestigationNotebook"/);
  assert.match(source, /<InvestigationNotebook \/>/);
  assert.match(layoutSource, /key:\s*"investigation-notebook"/);
  assert.match(layoutSource, /labelKey:\s*"app\.nav\.notebook"/);
});

test("API client exposes Agent Chat contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface AgentChatRequest/);
  assert.match(source, /export interface AgentChatResponse/);
  assert.match(source, /tool_calls:\s*AgentToolCall\[\]/);
  assert.match(source, /export async function sendAgentChat/);
  assert.match(source, /export interface AgentRunAccepted/);
  assert.match(source, /export interface AgentRunStatus/);
  assert.match(source, /export interface AgentRunHistoryResponse/);
  assert.match(source, /export async function getAgentRun/);
  assert.match(source, /export async function listAgentRuns/);
  assert.match(source, /isAgentRunAccepted/);
  assert.match(source, /\/api\/agent\/chat/);
  assert.match(source, /\/api\/agent\/runs/);
});

test("API client exposes case-local operator confirmation contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface AgentConfirmation/);
  assert.match(source, /export interface AgentConfirmationListResponse/);
  assert.match(source, /export interface AgentConfirmationResolveResponse/);
  assert.match(source, /confirmation_request\?: AgentConfirmation/);
  assert.match(source, /export async function listAgentConfirmations/);
  assert.match(source, /export async function resolveAgentConfirmation/);
  assert.match(source, /\/api\/agent\/confirmations/);
  assert.match(source, /decision: "approved" \| "rejected"/);
});

test("API client exposes commercial 5A Action Approval contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface ActionApproval/);
  assert.match(source, /export interface ActionApprovalListResponse/);
  assert.match(source, /export interface ActionApprovalResolveResponse/);
  assert.match(source, /export class CommandApprovalRequiredError extends Error/);
  assert.match(source, /response\.status === 428/);
  assert.match(source, /command_executed === false/);
  assert.match(source, /export async function listActionApprovals/);
  assert.match(source, /export async function resolveActionApproval/);
  assert.match(source, /\/api\/agent\/action-approvals/);
  assert.match(source, /operator_label: operatorLabel/);
  assert.match(source, /result_command_id\?: string/);
  assert.match(source, /result_evidence_id\?: string/);
});

test("API client exposes bounded Cloud Evidence Egress authority contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export type CloudEvidenceDataCategory/);
  assert.match(source, /export interface CloudEvidenceAuthorization/);
  assert.match(source, /self_declared_operator:\s*true/);
  assert.match(source, /authenticated_identity:\s*false/);
  assert.match(source, /export interface CloudEvidenceTransfer/);
  assert.match(source, /raw_excerpt_in_payload:\s*false/);
  assert.match(source, /export async function listCloudEvidenceAuthorizations/);
  assert.match(source, /export async function createCloudEvidenceAuthorization/);
  assert.match(source, /export async function revokeCloudEvidenceAuthorization/);
  assert.match(source, /export async function listCloudEvidenceTransfers/);
  assert.match(source, /\/api\/agent\/cloud-evidence-authorizations/);
  assert.match(source, /\/api\/agent\/cloud-evidence-transfers/);
});

test("AI Console mounts default-deny Cloud Evidence authority and metadata inspector", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const source = readSource("components/CloudEvidenceEgressPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(consoleSource, /LazyCloudEvidenceEgressPanel/);
  assert.match(consoleSource, /<LazyCloudEvidenceEgressPanel caseId=\{caseId\} \/>/);
  assert.match(consoleSource, /taskDrawerOpen && \([\s\S]*?LazyCloudEvidenceEgressPanel/);
  assert.match(source, /Customer-authorized MiniMax Evidence Egress/);
  assert.match(source, /egress\.boundaryTitle/);
  assert.match(catalog, /案件级预授权不是无限上传许可/);
  assert.match(catalog, /Default deny/);
  assert.match(source, /self-declared/);
  assert.match(catalog, /不是认证身份/);
  assert.match(catalog, /不覆盖操作员手工粘贴到聊天框的数据/);
  assert.match(catalog, /Full-Access Command主动外传/);
  assert.match(source, /Transfer inspector（metadata only）/);
  assert.match(catalog, /Raw bytes hidden/);
  assert.match(catalog, /provider uncertainty禁止自动重试/);
  assert.doesNotMatch(source, /MiniMax_API_KEY/);
});

test("App mounts AI Investigation Console as first section", () => {
  const source = readSource("App.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");
  const consoleIndex = source.indexOf("<AIInvestigationConsole key={caseId} />");
  const dashboardIndex = source.indexOf("<Dashboard />");

  assert.match(source, /import AIInvestigationConsole from "\.\/pages\/AIInvestigationConsole"/);
  assert.ok(consoleIndex > -1);
  assert.ok(consoleIndex < dashboardIndex);
  assert.match(layoutSource, /key:\s*"ai-investigation-console"/);
  assert.match(layoutSource, /labelKey:\s*"app\.nav\.console"/);
});

test("AI Investigation Console renders chat plan tool calls and chips", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const materialSource = readSource("components/ConversationMaterialSurfaces.tsx");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(source, /sendAgentChat/);
  assert.match(source, /getAgentRun/);
  assert.match(source, /listAgentRuns/);
  assert.match(source, /t\("console\.history\.title"\)/);
  assert.match(catalogSource, /"console\.history\.title": "最近调查记录"/);
  assert.match(source, /t\("console\.history\.view"\)/);
  assert.match(source, /setSelectedTurnId/);
  assert.match(source, /history_integrity_status/);
  assert.match(source, /result_status === "available"/);
  assert.match(source, /turns\.slice\(0, 3\)/);
  assert.match(
    source,
    /conversation_context:\s*turns\.slice\(0, 3\)\.map\(\(turn\) => \(\{\s*turn_id: turn\.turn_id\s*\}\)\)/
  );
  assert.doesNotMatch(
    source,
    /conversation_context:[\s\S]{0,300}assistant_message/
  );
  assert.match(source, /t\("console\.turn\.context"/);
  assert.match(source, /runtime_context\?\.conversation_context/);
  assert.match(source, /statusPayload\.case_id !== (?:targetCaseId|accepted\.case_id)/);
  assert.match(source, /t\("console\.error\.crossCaseRun"\)/);
  assert.match(source, /t\("console\.runtime\.title"\)/);
  assert.match(source, /t\("console\.runtime\.threadId"\)/);
  assert.match(source, /t\("console\.runtime\.turnId"\)/);
  assert.match(source, /t\("console\.runtime\.retry"\)/);
  assert.match(source, /localStorage/);
  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /t\("console\.turn\.openArtifact"\)/);
  assert.match(source, /ref_type: "rel_path"/);
  assert.match(source, /artifact: "file"/);
  assert.doesNotMatch(source, /ref_type: "rel_path",\s*ref: artifact\.rel_path,\s*artifact: "raw"/s);
  assert.match(source, /t\("console\.artifact\.open"\)/);
  assert.match(source, /useState\(\(\) => getComposerDraft\(caseId\)\)/);
  assert.doesNotMatch(source, /t\("console\.composer\.exampleMessage"\)/);
  assert.match(source, /t\("console\.turn\.toolCalls"\)/);
  assert.match(source, /t\("console\.turn\.evidence"\)/);
  assert.match(source, /t\("console\.turn\.artifacts"\)/);
  assert.match(source, /t\("console\.turn\.blockers"\)/);
  assert.match(source, /t\("console\.turn\.suggestions"\)/);
  assert.match(source, /className="console-policy-tag"/);
  assert.match(source, /uploadAgentAttachment/);
  assert.match(source, /listAgentAttachments/);
  assert.match(source, /t\("console\.attachment\.title"\)/);
  assert.match(catalogSource, /"console\.attachment\.awaitingImport"/);
  assert.match(catalogSource, /SHA256.*Audit/);
  assert.match(source, /outcome_unknown/);
  assert.match(materialSource, /t\("console\.attachment\.unknown"\)/);
  assert.match(source, /call\.tool_name === "task_transition"/);
  assert.match(source, /t\("console\.tool\.workflowAdvisory"\)/);
  assert.match(source, /call\.tool_name === "graph_hypothesis_commit"/);
  assert.match(source, /t\("console\.tool\.hypothesisAdvisory"\)/);
  assert.match(source, /t\("console\.tool\.graphNode"\)/);
  assert.match(source, /t\("console\.tool\.graphEdges"\)/);
  assert.match(source, /call\.graph_refs\.edge_ids\.map/);
  assert.match(source, /call\.audit_refs\.map/);
  assert.match(source, /call\.blockers\.map/);
  assert.match(source, /listAgentConfirmations/);
  assert.match(source, /resolveAgentConfirmation/);
  assert.match(source, /t\("console\.confirmation\.title"\)/);
  assert.match(source, /call\.tool_name === "confirmation_request"/);
  assert.match(catalogSource, /confirmation_status_read/);
  assert.match(source, /t\("console\.confirmation\.sourceRun"\)/);
  assert.match(source, /t\("console\.confirmation\.sourceToolCall"\)/);
  assert.match(source, /t\("console\.approval\.approve"\)/);
  assert.match(source, /t\("console\.approval\.reject"\)/);
  assert.match(source, /response\.continuation_message/);
  assert.match(source, /onClick=\{\(\) => void submit\(continuationDraft\)\}/);
  assert.match(source, /t\("console\.run\.continue"\)/);
  assert.match(source, /t\("console\.confirmation\.summary"/);
  assert.match(source, /className="console-workbench-grid"/);
  assert.match(source, /className="console-run-stream"/);
  assert.match(source, /className="console-action-rail"/);
  assert.match(source, /className="console-tool-call-list"/);
  assert.match(source, /grid=\{\{\s*gutter:\s*12,\s*column:\s*1\s*\}\}/);
  assert.match(
    stylesSource,
    /\.console-run-stream,\s*\.console-action-rail\s*\{[\s\S]*?grid-template-columns:\s*minmax\(0,\s*1fr\)/
  );
  assert.match(
    stylesSource,
    /\.console-turn-view,\s*\.console-turn-view > \.ant-space-item\s*\{[\s\S]*?min-width:\s*0;[\s\S]*?max-width:\s*100%;/
  );
  assert.match(source, /className="panel console-rail-panel console-turn-inspector"/);
  assert.match(source, /toolCallSemantic\(call\)/);
  assert.match(source, /call\.status === "outcome_unknown"/);
});

test("AI Investigation Console renders deterministic Mission Control before the composer", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const missionSource = readSource("components/MissionControlHeader.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /getCaseMission/);
  assert.match(clientSource, /traceusb\.mission_control\.v1/);
  assert.match(source, /getCaseMission\(targetCaseId\)/);
  assert.match(source, /<LazyMissionControlHeader/);
  assert.match(source, /import\("\.\.\/components\/MissionControlHeader"\)/);
  assert.match(source, /taskDrawerOpen && \(/);
  assert.match(missionSource, /coverage\.verified_claim_count/);
  assert.match(missionSource, /pending_confirmations\.count/);
  assert.match(missionSource, /pending_approvals\.count/);
  assert.match(missionSource, /firstAction\?\.requires_explicit_operator_action/);
  assert.match(missionSource, /latest_run_ref/);
  assert.match(missionSource, /runtimeRunStatusLabel/);
  assert.match(missionSource, /formatRuntimeRunUpdatedAt/);
  assert.match(missionSource, /latestRunUpdatedAt/);
  assert.match(missionSource, /const \{ locale, t \} = useI18n\(\)/);
  assert.match(missionSource, /onOpenRun/);
  assert.match(missionSource, /mission\.blockers\[0\]/);
  assert.match(missionSource, /console-mission-blocker-summary/);
  assert.match(source, /scrollIntoView/);
  assert.match(source, /requestGeneration\.current !== generation/);
  assert.match(source, /refreshMission\(generation, caseId\)/);
  assert.match(catalogSource, /"console\.mission\.title": "Mission Control"/);
  assert.match(catalogSource, /"console\.mission\.boundary"/);
  assert.match(stylesSource, /\.console-mission-metrics/);
  assert.match(stylesSource, /\.console-mission-footer/);
  assert.match(stylesSource, /\.console-mission-run-ref/);
  assert.match(catalogSource, /"console\.mission\.openRun"/);
  assert.match(catalogSource, /"console\.mission\.runStatus\.interrupted"/);
});

test("AI Investigation Console renders the Evidence-backed Case Dossier Findings surface", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const findingsSource = readSource("components/CaseFindingsPanel.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /interface CaseFindingsResponse/);
  assert.match(clientSource, /traceusb\.case_findings\.v1/);
  assert.match(clientSource, /export async function getCaseFindings/);
  assert.match(source, /getCaseFindings\(targetCaseId\)/);
  assert.match(source, /<LazyCaseFindingsPanel/);
  assert.match(source, /import\("\.\.\/components\/CaseFindingsPanel"\)/);
  assert.match(findingsSource, /finding\.confirmed_fact/);
  assert.match(findingsSource, /advisoryHypothesis/);
  assert.match(catalogSource, /"console\.findings\.category\.hypothesis"/);
  assert.match(catalogSource, /"console\.findings\.disposition\.hypothesis"/);
  assert.match(findingsSource, /onOpenEvidence/);
  assert.match(source, /ref_type: "evidence"/);
  assert.match(findingsSource, /console\.findings\.emptyBoundary/);
  assert.match(findingsSource, /console\.findings\.refreshFailedDescription/);
  assert.match(findingsSource, /console-findings-refresh-warning/);
  assert.match(catalogSource, /"console\.findings\.title": "Evidence-backed Findings"/);
  assert.match(catalogSource, /"console\.findings\.category\.attribution"/);
  assert.match(catalogSource, /"console\.findings\.category\.attribution": "Incident attribution"/);
  assert.match(stylesSource, /\.console-findings-list/);
  assert.match(stylesSource, /\.console-finding-card\.is-confirmed/);
  assert.match(stylesSource, /\.console-finding-card\.is-advisory/);
});

test("AI Investigation Console renders a bilingual read-only Case Dossier delivery strip", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /interface CaseDossierResponse/);
  assert.match(clientSource, /traceusb\.case_dossier\.v1/);
  assert.match(clientSource, /export async function getCaseDossier/);
  assert.match(source, /getCaseDossier\(targetCaseId\)/);
  assert.match(source, /<CaseDossierDeliveryStrip/);
  assert.match(source, /latest_run/);
  assert.match(source, /completed_race/);
  assert.match(source, /outcome_unknown/);
  assert.match(source, /authority_degraded/);
  assert.match(source, /localizeHandoffReason/);
  assert.match(source, /localizeHandoffAction/);
  assert.match(source, /handoffRefSummary/);
  assert.match(source, /continuation_status/);
  assert.match(source, /deliveryActionOwnerLabel/);
  assert.match(source, /nextActionOwner/);
  assert.match(source, /console\.dossier\.runBoundary/);
  assert.match(source, /requestGeneration\.current !== generation/);
  assert.match(catalogSource, /"console\.dossier\.title": "交付与接力状态"/);
  assert.match(catalogSource, /"console\.dossier\.title": "Delivery & continuation status"/);
  assert.match(catalogSource, /"console\.dossier\.handoff\.reviewRequired"/);
  assert.match(catalogSource, /"console\.dossier\.run\.authorityDegraded"/);
  assert.match(catalogSource, /"console\.dossier\.handoffReasons"/);
  assert.match(catalogSource, /"console\.dossier\.handoffRefs\.evidence"/);
  assert.match(catalogSource, /"console\.dossier\.readiness\.owner\.operator"/);
  const handoffPresentation = readSource("i18n/handoffPresentation.ts");
  assert.match(handoffPresentation, /HANDOFF_READINESS_REASON_KEYS/);
  assert.match(handoffPresentation, /HANDOFF_READINESS_ACTION_KEYS/);
  assert.match(stylesSource, /\.console-dossier-delivery-grid/);
  assert.match(stylesSource, /\.console-dossier-metric\.is-warning/);
});

test("AI Investigation Console exposes Review-to-Delivery integrity trust states", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const panelSource = readSource("components/ReviewDeliveryTrustPanel.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /interface InvestigationReviewConsumerResponse/);
  assert.match(clientSource, /traceusb\.investigation_review_consumer\.v1/);
  assert.match(clientSource, /export async function getInvestigationReviewConsumer/);
  assert.match(clientSource, /reports\/review\/consumer/);
  assert.match(source, /<ReviewDeliveryTrustPanel/);
  assert.match(source, /reviewRefreshToken/);
  assert.match(panelSource, /"loading"/);
  assert.match(panelSource, /"verified"/);
  assert.match(panelSource, /"not_found"/);
  assert.match(panelSource, /"conflict"/);
  assert.match(panelSource, /"error"/);
  assert.match(panelSource, /"stale"/);
  assert.match(panelSource, /requestGeneration/);
  assert.match(panelSource, /requestGeneration\.current !== requestId/);
  assert.match(panelSource, /projection && !caseChanged/);
  assert.match(panelSource, /traceusb:review-saved/);
  assert.match(panelSource, /statusCode === 404/);
  assert.match(panelSource, /statusCode === 409/);
  assert.match(panelSource, /setStatus\("stale"\)/);
  assert.match(panelSource, /advisoryTag/);
  assert.match(panelSource, /confirmedFactTag/);
  assert.match(panelSource, /rel_path/);
  assert.match(panelSource, /sha256/);
  assert.doesNotMatch(panelSource, /abs_path/);
  assert.doesNotMatch(panelSource, /stdout/);
  assert.doesNotMatch(panelSource, /stderr/);
  assert.match(catalogSource, /"console\.reviewTrust\.verified": "Review 完整性已复核"/);
  assert.match(catalogSource, /"console\.reviewTrust\.verified": "Review integrity verified"/);
  assert.match(catalogSource, /"console\.reviewTrust\.conflict": "Review authority conflict"/);
  assert.match(catalogSource, /"console\.reviewTrust\.boundary"/);
  assert.match(stylesSource, /\.review-delivery-trust-panel/);
  assert.match(stylesSource, /\.review-delivery-trust-artifact-list/);
  const notebookSource = readPageSource("InvestigationNotebook.tsx");
  assert.match(notebookSource, /new CustomEvent\("traceusb:review-saved"/);
});

test("AI Investigation Console exposes Evidence-linked response guidance without execution", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const panelSource = readSource("components/ResponseGuidancePanel.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /interface ResponseGuidanceResponse/);
  assert.match(clientSource, /traceusb\.response_guidance\.v1/);
  assert.match(clientSource, /export async function getCaseResponseGuidance/);
  assert.match(clientSource, /response-guidance/);
  assert.match(source, /<ResponseGuidancePanel/);
  assert.match(source, /responseGuidanceRefreshToken/);
  assert.match(panelSource, /"review_required"/);
  assert.match(panelSource, /"degraded"/);
  assert.match(panelSource, /"stale"/);
  assert.match(panelSource, /function resolveGuidanceStatus/);
  assert.match(panelSource, /default:\s*return "degraded"/);
  assert.match(panelSource, /projection\?\.case_id === caseId/);
  assert.match(panelSource, /requestGeneration\.current !== requestId/);
  assert.match(panelSource, /projection && !caseChanged/);
  assert.match(panelSource, /ACTION_PRESENTATION/);
  assert.match(panelSource, /PRECONDITION_PRESENTATION/);
  assert.match(panelSource, /REVIEW_REASON_PRESENTATION/);
  assert.doesNotMatch(panelSource, /\{item\.title\}/);
  assert.doesNotMatch(panelSource, /\{item\.summary\}/);
  assert.doesNotMatch(panelSource, /\{item\.priority\}/);
  assert.doesNotMatch(panelSource, /\{item\.reason_code\}/);
  assert.match(panelSource, /notExecuted/);
  assert.match(panelSource, /operatorDecision/);
  assert.doesNotMatch(panelSource, /executeCommand|runCommand|fetch\(.*command/i);
  assert.match(catalogSource, /"console\.responseGuidance\.title": "证据关联处置建议"/);
  assert.match(catalogSource, /"console\.responseGuidance\.title": "Evidence-linked response guidance"/);
  assert.match(catalogSource, /"console\.responseGuidance\.boundary"/);
  assert.match(catalogSource, /"console\.responseGuidance\.action\.remediationReview\.title"/);
  assert.match(catalogSource, /"console\.responseGuidance\.priority\.high"/);
  assert.match(catalogSource, /"console\.responseGuidance\.reason\.unsupportedSemantics"/);
  assert.match(stylesSource, /\.response-guidance-panel/);
  assert.match(stylesSource, /\.response-guidance-card/);
});

test("Final report delivery trust exposes bounded history and verified-only downloads", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const progressSource = readPageSource("AiProgress.tsx");
  const panelSource = readSource("components/FinalReportDeliveryTrustPanel.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(clientSource, /interface FinalReportDeliveryResponse/);
  assert.match(clientSource, /traceusb\.final_report_delivery\.v1/);
  assert.match(clientSource, /getFinalReportDelivery/);
  assert.match(clientSource, /finalReportDeliveryDownloadUrl/);
  assert.match(clientSource, /reports\/final-delivery/);
  assert.match(source, /<FinalReportDeliveryTrustPanel/);
  assert.match(progressSource, /<FinalReportDeliveryTrustPanel/);
  assert.match(progressSource, /traceusb:final-report-saved/);
  assert.match(panelSource, /"loading"/);
  assert.match(panelSource, /"verified"/);
  assert.match(panelSource, /"not_found"/);
  assert.match(panelSource, /"stale"/);
  assert.match(panelSource, /"conflict"/);
  assert.match(panelSource, /"error"/);
  assert.match(panelSource, /requestGeneration/);
  assert.match(panelSource, /requestGeneration\.current !== requestId/);
  assert.match(panelSource, /payload\.case_id !== caseId/);
  assert.match(panelSource, /traceusb:final-report-saved/);
  assert.match(panelSource, /item\.can_download/);
  assert.match(panelSource, /item\.rel_path/);
  assert.doesNotMatch(panelSource, /abs_path/);
  assert.doesNotMatch(panelSource, /stdout/);
  assert.doesNotMatch(panelSource, /stderr/);
  assert.match(catalogSource, /"console\.finalReportTrust\.title": "最终报告交付完整性"/);
  assert.match(catalogSource, /"console\.finalReportTrust\.title": "Final report delivery integrity"/);
  assert.match(catalogSource, /"console\.finalReportTrust\.notApproval"/);
  assert.match(catalogSource, /"console\.finalReportTrust\.artifactStatus\.conflict"/);
  assert.match(stylesSource, /\.final-report-delivery-trust-panel/);
  assert.match(stylesSource, /\.final-report-delivery-trust-artifact/);
});

test("Case Graph contains wide evidence tables without widening the document", () => {
  const source = readPageSource("CaseGraph.tsx");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(source, /className="case-graph-result"/);
  assert.match(source, /className="case-graph-table-scroll"/);
  assert.match(source, /aria-label=\{t\("graph\.evidenceTableScrollLabel"\)\}/);
  assert.match(catalogSource, /"graph\.evidenceTableScrollLabel": "Evidence table; scroll horizontally to view all columns"/);
  assert.match(stylesSource, /\.case-graph-table-scroll[\s\S]*overflow-x: auto/);
  assert.match(stylesSource, /\.case-graph-result[\s\S]*min-width: 0/);
  assert.doesNotMatch(stylesSource, /body\s*\{[^}]*overflow-x:\s*hidden/);
});

test("AI Investigation Console renders separate High-risk Action Approval authority", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.match(source, /listActionApprovals/);
  assert.match(source, /resolveActionApproval/);
  assert.match(source, /t\("console\.approval\.title"\)/);
  assert.match(source, /actionPolicyProfile/);
  assert.match(source, /getSystemReadiness/);
  assert.match(catalogSource, /one-action/);
  assert.match(catalogSource, /one-use/);
  assert.match(catalogSource, /30-minute/);
  assert.match(source, /t\("console\.approval\.commandPreview"\)/);
  assert.match(source, /t\("console\.approval\.operatorLabelTitle"\)/);
  assert.match(source, /t\("console\.approval\.operatorLabelDescription"\)/);
  assert.match(source, /t\("console\.approval\.approvedNotExecuted"\)/);
  assert.match(source, /t\("console\.approval\.prepareRetry"\)/);
  assert.match(source, /result_command_id/);
  assert.match(source, /result_evidence_id/);
  assert.match(source, /status === "orphaned"/);
});

test("Bilingual shell defaults to zh-CN and fails safe for unknown locale", () => {
  const catalogSource = readSource("i18n/catalog.ts");
  const contextSource = readSource("i18n/I18nContext.tsx");
  const mainSource = readSource("main.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");

  assert.match(catalogSource, /SUPPORTED_LOCALES = \["zh-CN", "en-US"\] as const/);
  assert.match(catalogSource, /DEFAULT_LOCALE: AppLocale = "zh-CN"/);
  assert.match(catalogSource, /LOCALE_STORAGE_KEY = "traceusb\.locale"/);
  assert.match(
    catalogSource,
    /return value === "en-US" \|\| value === "zh-CN" \? value : DEFAULT_LOCALE/
  );
  assert.match(catalogSource, /const enUS: Record<I18nKey, string>/);
  assert.match(contextSource, /window\.localStorage\.getItem\(LOCALE_STORAGE_KEY\)/);
  assert.match(contextSource, /window\.localStorage\.setItem\(LOCALE_STORAGE_KEY, resolved\)/);
  assert.match(contextSource, /document\.documentElement\.lang = locale/);
  assert.match(mainSource, /locale === "en-US" \? enUS : zhCN/);
  assert.match(layoutSource, /<Segmented/);
  assert.match(layoutSource, /setLocale\(value as "zh-CN" \| "en-US"\)/);
  assert.match(layoutSource, /labelKey: "app\.nav\.console"/);
  assert.match(layoutSource, /labelKey: "app\.nav\.evidence"/);
});

test("AI Console Wave B uses a bilingual workbench and explicit evidence semantics", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
  assert.match(catalogSource, /"console\.workbench\.runStream"/);
  assert.match(catalogSource, /"console\.workbench\.actionRail"/);
  assert.match(catalogSource, /"console\.workbench\.turnInspector"/);
  assert.match(catalogSource, /"console\.approval\.operatorLabelDescription"/);
  assert.match(catalogSource, /"console\.confirmation\.immutableDecision"/);
  assert.match(catalogSource, /"console\.attachment\.unknown"/);
  assert.match(stylesSource, /\.console-workbench-grid/);
  assert.match(stylesSource, /\.console-action-rail/);
  assert.match(stylesSource, /\.semantic-confirmed::before/);
  assert.match(stylesSource, /\.semantic-advisory::before/);
  assert.match(stylesSource, /\.semantic-blocker::before/);
  assert.match(stylesSource, /\.semantic-approval::before/);
  assert.match(stylesSource, /\.console-tool-card\.semantic-outcome-unknown/);
});

test("Wave C2 Notebook and Command inspectors use the bilingual catalog", () => {
  const notebookSource = readPageSource("InvestigationNotebook.tsx");
  const commandSource = readPageSource("CommandCenter.tsx");
  const outputSource = readSource("components/CommandOutput.tsx");
  const artifactSource = readSource("components/ArtifactViewerDrawer.tsx");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.doesNotMatch(notebookSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(commandSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(outputSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(artifactSource, /[\u3400-\u9fff]/);
  assert.match(notebookSource, /useI18n/);
  assert.match(commandSource, /useI18n/);
  assert.match(outputSource, /useI18n/);
  assert.match(artifactSource, /useI18n/);
  assert.match(catalogSource, /"notebook\.boundaryDescription"/);
  assert.match(catalogSource, /"command\.policyDescription"/);
  assert.match(catalogSource, /"artifact\.binaryDescription"/);
  assert.match(catalogSource, /Command execution workspace/);
});

test("Wave C3 Dashboard NAT and Recommendations use the bilingual catalog", () => {
  const dashboardSource = readPageSource("Dashboard.tsx");
  const natSource = readPageSource("NatTrace.tsx");
  const recommendationsSource = readPageSource("AiRecommendations.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.doesNotMatch(dashboardSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(natSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(recommendationsSource, /[\u3400-\u9fff]/);
  assert.match(dashboardSource, /useI18n/);
  assert.match(natSource, /useI18n/);
  assert.match(recommendationsSource, /useI18n/);
  assert.match(catalogSource, /"dashboard\.boundary"/);
  assert.match(catalogSource, /"nat\.emptyDescription"/);
  assert.match(catalogSource, /"recommendations\.boundary"/);
  assert.match(recommendationsSource, /previousDefaultFocus/);
  assert.match(layoutSource, /useWorkspaceNavigation/);
  assert.match(layoutSource, /handleWorkspaceOpen\(key as WorkspaceId\)/);
  assert.doesNotMatch(layoutSource, /scrollIntoView/);
  assert.doesNotMatch(layoutSource, /new IntersectionObserver/);
});

test("Wave C4 Import Mapping and Egress surfaces use the bilingual catalog", () => {
  const scenarioSource = readPageSource("ScenarioImport.tsx");
  const importSource = readPageSource("LogImport.tsx");
  const mappingSource = readSource("components/FieldMappingPanel.tsx");
  const egressSource = readSource("components/CloudEvidenceEgressPanel.tsx");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.doesNotMatch(scenarioSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(importSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(mappingSource, /[\u3400-\u9fff]/);
  assert.doesNotMatch(egressSource, /[\u3400-\u9fff]/);
  assert.match(scenarioSource, /useI18n/);
  assert.match(importSource, /useI18n/);
  assert.match(mappingSource, /useI18n/);
  assert.match(egressSource, /useI18n/);
  assert.match(catalogSource, /"scenario\.validationBoundary"/);
  assert.match(catalogSource, /"import\.bundleDescription"/);
  assert.match(catalogSource, /"mapping\.derivedDescription"/);
  assert.match(catalogSource, /"egress\.boundaryDescription"/);
});

test("Wave D1 shell exposes keyboard landmarks and reduced-motion navigation", () => {
  const layoutSource = readSource("components/AppLayout.tsx");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const catalogSource = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(layoutSource, /className="skip-link" href="#main-content"/);
  assert.match(
    layoutSource,
    /<nav aria-label=\{t\("app\.a11y\.primaryNavigation"\)\}>/
  );
  assert.match(layoutSource, /id="main-content"/);
  assert.match(layoutSource, /tabIndex=\{-1\}/);
  assert.match(layoutSource, /aria-label=\{t\("app\.a11y\.mainContent"\)\}/);
  assert.match(layoutSource, /role="group"/);
  assert.doesNotMatch(layoutSource, /scrollIntoView/);
  assert.doesNotMatch(layoutSource, /window\.matchMedia\(/);
  assert.match(layoutSource, /section\.focus\(\{ preventScroll: true \}\)/);
  assert.doesNotMatch(consoleSource, /<main className="console-run-stream"/);
  assert.match(consoleSource, /<section[\s\S]*?className="console-run-stream"/);
  assert.match(catalogSource, /"app\.a11y\.skipToMain": "跳到主要内容"/);
  assert.match(catalogSource, /"app\.a11y\.skipToMain": "Skip to main content"/);
  assert.match(stylesSource, /\.skip-link:focus-visible/);
  assert.match(stylesSource, /:focus-visible/);
  assert.match(
    stylesSource,
    /\.app-sider \{[\s\S]*?overflow-x: hidden;[\s\S]*?overflow-y: auto;/
  );
  assert.match(
    stylesSource,
    /\.sider-case-context \{[\s\S]*?min-width: 0;/
  );
  assert.match(stylesSource, /@media \(prefers-reduced-motion: reduce\)/);
  assert.match(stylesSource, /animation-iteration-count: 1 !important/);
});

test("Wave D2 essential text pairs meet WCAG AA contrast targets", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const stylesSource = readSource("styles.css");
  const panel = rgbFromHex("#ffffff");
  const sider = rgbFromHex("#0b1628");
  const pairs = [
    ["primary text", rgbFromHex("#142033"), panel],
    ["muted text", rgbFromHex("#66758a"), panel],
    ["primary action", rgbFromHex("#2f6df6"), panel],
    ["inverse primary action", panel, rgbFromHex("#2f6df6")],
    [
      "sidebar group title",
      compositeRgb(rgbFromHex("#94a3b8"), sider, 0.82),
      sider
    ],
    [
      "dark hero body",
      compositeRgb(rgbFromHex("#e2e8f0"), sider, 0.78),
      sider
    ]
  ];

  for (const [name, foreground, background] of pairs) {
    assert.ok(
      contrastRatio(foreground, background) >= 4.5,
      `${name} must meet the 4.5:1 normal-text threshold`
    );
  }
  assert.match(
    stylesSource,
    /\.app-menu \.ant-menu-item-group-title \{[\s\S]*?color: rgba\(148, 163, 184, 0\.82\) !important;/
  );
  assert.match(stylesSource, /\.semantic-confirmed::before/);
  assert.match(stylesSource, /\.semantic-advisory::before/);
  assert.match(stylesSource, /\.semantic-blocker::before/);
  assert.match(stylesSource, /\.semantic-approval::before/);
  assert.match(
    stylesSource,
    /\.console-tool-card\.semantic-outcome-unknown \{[\s\S]*?repeating-linear-gradient/
  );
  assert.match(
    stylesSource,
    /@media \(max-width: 1100px\) \{[\s\S]*?\.readiness-panel \.ant-descriptions-row \{[\s\S]*?display: block !important;/
  );
  assert.match(consoleSource, /const \[inputRequired, setInputRequired\]/);
  assert.match(
    consoleSource,
    /inputRequired \? t\("console\.error\.inputRequired"\) : error/
  );
});

test("CommandCenter handles commercial 5A HTTP 428 without automatic retry", () => {
  const source = readPageSource("CommandCenter.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /CommandApprovalRequiredError/);
  assert.match(source, /policy_approval_id/);
  assert.match(source, /evidence_ids: parseIdentifierList/);
  assert.match(source, /task_ids: parseIdentifierList/);
  assert.match(source, /command\.approvalRequired/);
  assert.match(catalog, /请到 AI Investigation Console/);
  assert.match(catalog, /批准不会自动执行/);
  assert.match(catalog, /同一 approval ID/);
  assert.match(source, /command\.viewApprovals/);
});

test("InvestigationNotebook renders aggregation and review-first Task drafts", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const presentation = readSource("i18n/notebookPresentation.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /getCaseNotebook/);
  assert.match(source, /createTask/);
  assert.match(source, /Investigation Notebook/);
  assert.match(source, /notebook\.guidanceTitle/);
  assert.match(source, /workflow_guidance/);
  assert.match(source, /notebook\.guidanceBoundaryTitle/);
  assert.match(source, /notebook\.checklistTitle/);
  assert.match(source, /operator_checklist/);
  assert.match(source, /target_section/);
  assert.match(source, /target_panel/);
  assert.match(source, /openWorkspace\(targetSection\)/);
  assert.match(source, /isWorkspaceId\(stage\.target_section\)/);
  assert.match(source, /notebook\.openWorkbench/);
  assert.match(catalog, /done、active、pending 与 manual_check/);
  assert.match(catalog, /End-to-end operator workflow stages/);
  assert.match(source, /localizedChecklistReason/);
  assert.match(source, /localizedChecklistNextAction/);
  assert.match(presentation, /localizedChecklistTargetLabel/);
  assert.match(catalog, /"notebook\.checklist\.manualCheck": "manual check required"/);
  assert.match(source, /advisory \/ not confirmed/);
  assert.match(source, /notebook\.currentState/);
  assert.match(source, /notebook\.recentAiContext/);
  assert.match(source, /notebook\.timelineTitle/);
  assert.match(source, /notebook\.evidenceAndCommands/);
  assert.match(source, /notebook\.taskDraftsTitle/);
  assert.match(catalog, /AI rationale \/ next_steps 属于 advisory/);
  assert.match(source, /requires_explicit_create/);
  assert.match(source, /notebook\.taskDraftBoundaryTitle/);
});

test("CommandOutput exposes Artifact Viewer actions", () => {
  const source = readSource("components/CommandOutput.tsx");

  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /command\.openStdout/);
  assert.match(source, /command\.openStderr/);
  assert.match(source, /command\.openCommandEvidence/);
});

test("CommandCenter exposes Artifact Viewer actions for loop outputs", () => {
  const source = readPageSource("CommandCenter.tsx");

  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /command\.openStdout/);
  assert.match(source, /command\.openStderr/);
  assert.match(source, /command\.openEvidenceJson/);
});

test("EvidenceSearch exposes raw Evidence artifact viewer", () => {
  const source = readPageSource("EvidenceSearch.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /evidenceSearch\.openRaw/);
  assert.match(catalog, /"evidenceSearch\.openRaw": "Open raw Evidence"/);
});

test("InvestigationNotebook exposes Evidence and Command Artifact Viewer actions", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const stylesSource = readSource("styles.css");

  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /notebook\.openRawEvidence/);
  assert.match(source, /notebook\.openStdout/);
  assert.match(source, /notebook\.openStderr/);
  assert.match(source, /className="notebook-artifact-list-item"/);
  assert.match(
    stylesSource,
    /\.notebook-artifact-list-item > \.full-width \{[\s\S]*?flex: 1 1 240px;/
  );
  assert.match(
    stylesSource,
    /@media \(max-width: 1100px\) \{[\s\S]*?\.notebook-artifact-list-item > \.ant-list-item-action \{[\s\S]*?width: 100%;/
  );
});

test("InvestigationNotebook renders Customer Request Pack panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveCustomerRequestPack/);
  assert.match(source, /notebook\.requestPackTitle/);
  assert.match(source, /notebook\.requestPackGenerate/);
  assert.match(source, /advisory/);
  assert.match(catalog, /不写入 Graph、Task 或 confirmed fact/);
  assert.match(catalog, /客户回复后/);
  assert.match(source, /requestPackResult/);
});

test("API client exposes Blocker Recovery Link contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface BlockerRecoveryLinkRequest/);
  assert.match(source, /export interface BlockerRecoveryLinkResponse/);
  assert.match(source, /auto_resumes_task/);
  assert.match(source, /export async function linkBlockerRecoveryReply/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/blocker-recovery\/link/);
});

test("API client exposes Web Log Analysis contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface WebLogAnalysisRequest/);
  assert.match(source, /commit:\s*boolean/);
  assert.match(source, /assume_year\?:\s*number/);
  assert.match(source, /export interface WebLogAnalysisResponse/);
  assert.match(source, /findings:\s*WebLogAnalysisFinding\[\]/);
  assert.match(source, /correlations:\s*WebLogAnalysisCorrelation\[\]/);
  assert.match(source, /export async function runWebLogAnalysis/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/web-log-analysis/);
});

test("API client exposes Linux Quick Triage Analysis contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface LinuxTriageAnalysisRequest/);
  assert.match(source, /commit:\s*boolean/);
  assert.match(source, /assume_year\?:\s*number/);
  assert.match(source, /export interface LinuxTriageAnalysisResponse/);
  assert.match(source, /processes:\s*LinuxTriageProcess\[\]/);
  assert.match(source, /network_connections:\s*LinuxTriageNetworkConnection\[\]/);
  assert.match(source, /findings:\s*LinuxTriageFinding\[\]/);
  assert.match(source, /hypotheses:\s*LinuxTriageHypothesis\[\]/);
  assert.match(source, /export async function runLinuxTriageAnalysis/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/linux-triage-analysis/);
});

test("API client exposes Case Evidence Bundle contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseEvidenceBundleItem/);
  assert.match(source, /inclusion:\s*"copied" \| "manifest_only" \| string/);
  assert.match(source, /export interface CaseEvidenceBundleResponse/);
  assert.match(source, /zip_sha256:\s*string/);
  assert.match(source, /manifest_only_count:\s*number/);
  assert.match(source, /export async function saveCaseEvidenceBundle/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/exports\/bundle/);
});

test("API client exposes Case Evidence Bundle history and download contracts", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseEvidenceBundleListItem/);
  assert.match(source, /export interface CaseEvidenceBundleListResponse/);
  assert.match(source, /export async function listCaseEvidenceBundles/);
  assert.match(
    source,
    /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/exports\/bundles/
  );
  assert.match(source, /export function caseEvidenceBundleDownloadUrl/);
  assert.match(source, /CaseEvidenceBundleDownloadArtifact/);
  assert.match(source, /manifest_json/);
  assert.match(source, /manifest_md/);
  assert.match(source, /zip/);
});

test("API client exposes Case Archive export and restore contracts", () => {
  const source = readSource("api/client.ts");
  const restoreFunctionSource =
    source.match(/export async function restoreCaseArchive[\s\S]*?\n}/)?.[0] ?? "";

  assert.match(source, /export interface CaseArchiveExportResponse/);
  assert.match(source, /export interface CaseArchiveRestoreResponse/);
  assert.match(source, /export async function exportCaseArchive/);
  assert.match(source, /export async function restoreCaseArchive/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/archive/);
  assert.match(restoreFunctionSource, /new FormData\(\)/);
  assert.match(restoreFunctionSource, /\/api\/case-archives\/restore/);
  assert.doesNotMatch(restoreFunctionSource, /Content-Type/);
});

test("API client exposes Case Archive list and download contracts", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseArchiveListResponse/);
  assert.match(source, /export interface CaseArchiveListItem/);
  assert.match(source, /export async function listCaseArchives/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/archives/);
  assert.match(source, /export function caseArchiveDownloadUrl/);
  assert.match(source, /CaseArchiveDownloadArtifact/);
  assert.match(source, /manifest_json/);
  assert.match(source, /zip/);
});

test("API client exposes Offline Investigation Handoff contracts", () => {
  const source = readSource("api/client.ts");
  const restoreFunctionSource =
    source.match(/export async function restoreInvestigationHandoff[\s\S]*?\n}/)?.[0] ??
    "";

  assert.match(source, /export interface InvestigationHandoffExportResponse/);
  assert.match(source, /export interface InvestigationHandoffListResponse/);
  assert.match(source, /export interface InvestigationHandoffRestoreResponse/);
  assert.match(source, /export async function exportInvestigationHandoff/);
  assert.match(source, /export async function listInvestigationHandoffs/);
  assert.match(source, /export function investigationHandoffDownloadUrl/);
  assert.match(source, /InvestigationHandoffDownloadArtifact/);
  assert.match(source, /snapshot_json/);
  assert.match(source, /readme_zh/);
  assert.match(source, /readme_en/);
  assert.match(source, /continuation_readiness/);
  assert.match(source, /reason_codes: string\[\]/);
  assert.match(source, /claim_refs: string\[\]/);
  assert.match(restoreFunctionSource, /new FormData\(\)/);
  assert.match(restoreFunctionSource, /\/api\/investigation-handoffs\/restore/);
  assert.doesNotMatch(restoreFunctionSource, /Content-Type/);
});

test("Offline Investigation Handoff panel covers export history and integrity downloads", () => {
  const source = readSource("components/InvestigationHandoffPanel.tsx");
  const presentation = readSource("i18n/handoffPresentation.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /exportInvestigationHandoff/);
  assert.match(source, /listInvestigationHandoffs/);
  assert.match(source, /investigationHandoffDownloadUrl/);
  assert.match(source, /handoff\.confirmSensitiveTitle/);
  assert.match(source, /handoff\.boundaryDescription/);
  assert.match(source, /item\.status === "ready"/);
  assert.match(source, /snapshot_json/);
  assert.match(source, /readme_zh/);
  assert.match(source, /readme_en/);
  assert.match(source, /requestGeneration/);
  assert.match(source, /currentCaseRef\.current !== targetCaseId/);
  assert.match(source, /setHistory\(payload\);\s*setError\(null\)/);
  assert.match(source, /if \(disabled \|\| !caseId\.trim\(\)\)/);
  assert.match(source, /if \(disabled\) \{\s*setConfirmOpen\(false\)/);
  assert.match(source, /disabled: exportDisabled/);
  assert.match(source, /HANDOFF_STATUS_KEYS/);
  assert.match(source, /HANDOFF_WARNING_KEYS/);
  assert.match(presentation, /HANDOFF_READINESS_STATUS_KEYS/);
  assert.match(presentation, /HANDOFF_READINESS_REASON_KEYS/);
  assert.match(presentation, /export_investigation_handoff/);
  assert.match(source, /continuation_readiness/);
  assert.match(source, /review_required/);
  assert.match(source, /downloadable/);
  assert.match(source, /handoff\.warning\.auditAuthorityMissing/);
  assert.match(source, /handoff\.validationWarningTitle/);
  assert.match(source, /className="handoff-warning-list"/);
  assert.match(source, /handoff\.fileCount/);
  assert.match(source, /handoff\.sha256/);
  assert.match(catalog, /本地生成，不调用 MiniMax/);
  assert.match(catalog, /Generated locally without MiniMax/);
  assert.match(catalog, /完整原始案件数据/);
  assert.match(catalog, /complete raw case/);
  assert.match(catalog, /"handoff\.status\.ready": "可下载"/);
  assert.match(catalog, /"handoff\.status\.ready": "Ready to download"/);
  assert.match(catalog, /"handoff\.readiness\.reviewRequired": "Manual review required"/);
  assert.match(catalog, /"handoff\.readiness\.reason\.openBlockers": "The Case still has open blockers\."/);
  assert.match(
    catalog,
    /"handoff\.warning\.auditAuthorityMissing":\s*"The unique export Audit authority is missing\."/
  );
  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
});

test("API client exposes Evidence Pack retrieval and AI injection contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface EvidencePackRetrieveRequest/);
  assert.match(source, /export interface EvidencePackResponse/);
  assert.match(source, /export interface EvidencePackResult/);
  assert.match(source, /use_evidence_pack\?:\s*boolean/);
  assert.match(source, /evidence_pack_query\?:\s*string/);
  assert.match(source, /evidence_pack\?:\s*EvidencePackResponse/);
  assert.match(source, /export async function retrieveEvidencePack/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/evidence-pack\/retrieve/);
});

test("API client exposes Investigation Review export contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface InvestigationReviewResponse/);
  assert.match(source, /traceusb\.investigation_review\.v1/);
  assert.match(source, /export async function saveInvestigationReview/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/reports\/review/);
});

test("API client exposes final report variant contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export type ReportVariant = "full" \| "brief"/);
  assert.match(source, /schema_version:\s*string/);
  assert.match(source, /report_id:\s*string/);
  assert.match(source, /variant:\s*ReportVariant \| string/);
  assert.match(source, /side_effects:\s*Record<string,\s*boolean>/);
  assert.match(source, /variant\?:\s*ReportVariant/);
  assert.match(source, /URLSearchParams/);
});

test("InvestigationNotebook renders Final Report Draft polish panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveFinalReportDraft/);
  assert.match(source, /saveFinalReportDocx/);
  assert.match(source, /saveFinalReportPdf/);
  assert.match(source, /notebook\.reportTitle/);
  assert.match(source, /notebook\.reportTemplate/);
  assert.match(source, /Full/);
  assert.match(source, /Brief/);
  assert.match(catalog, /DRAFT - 待人工复核/);
  assert.match(catalog, /Confirmed Facts require Evidence ID/);
  assert.match(catalog, /does not render images/);
  assert.match(source, /finalReportVariant/);
  assert.match(source, /report_id/);
  assert.match(source, /variant/);
});

test("InvestigationNotebook renders Evidence Pack retrieval panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /retrieveEvidencePack/);
  assert.match(source, /notebook\.evidencePackBoundaryTitle/);
  assert.match(source, /notebook\.evidencePackRetrieve/);
  assert.match(source, /advisory \/ not confirmed/);
  assert.match(source, /evidencePackResult/);
  assert.match(source, /const \[evidencePackQuery,\s*setEvidencePackQuery\] = useState\(""\)/);
});

test("InvestigationNotebook renders Investigation Review panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveInvestigationReview/);
  assert.match(source, /notebook\.reviewTitle/);
  assert.match(source, /notebook\.reviewGenerate/);
  assert.match(source, /JSON \+ Markdown/);
  assert.match(catalog, /does not render images/);
  assert.match(source, /not confirmed/);
  assert.match(source, /investigationReviewResult/);
});

test("AI and Command pages expose opt-in Evidence Pack context controls", () => {
  const aiSource = readPageSource("AiRecommendations.tsx");
  const commandSource = readPageSource("CommandCenter.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(aiSource, /recommendations\.useEvidencePack/);
  assert.match(aiSource, /evidence_pack_query/);
  assert.match(aiSource, /Evidence Pack refs/);
  assert.match(commandSource, /command\.useEvidencePack/);
  assert.match(commandSource, /evidence_pack_query/);
  assert.match(commandSource, /command\.evidencePackContext/);
  assert.match(
    catalog,
    /"recommendations\.useEvidencePack": "使用 Evidence Pack context"/
  );
  assert.match(catalog, /"command\.useEvidencePack": "使用 Evidence Pack context"/);
});

test("InvestigationNotebook renders Blocker Recovery Link panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /linkBlockerRecoveryReply/);
  assert.match(source, /notebook\.recoveryTitle/);
  assert.match(source, /notebook\.recoveryLink/);
  assert.match(catalog, /客户回复必须先导入为 Evidence/);
  assert.match(catalog, /不会自动恢复 Task/);
  assert.match(catalog, /Task transition/);
  assert.match(source, /blockerRecoveryResult/);
});

test("InvestigationNotebook renders Web Log Analysis panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /runWebLogAnalysis/);
  assert.match(source, /notebook\.webLogTitle/);
  assert.match(source, /notebook\.webLogPreview/);
  assert.match(source, /notebook\.webLogCommit/);
  assert.match(source, /advisory/);
  assert.match(source, /not confirmed/);
  assert.match(source, /webLogAnalysisResult/);
  assert.match(catalog, /web_auth_candidate_path/);
});

test("InvestigationNotebook renders Linux Quick Triage panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /runLinuxTriageAnalysis/);
  assert.match(source, /notebook\.linuxTitle/);
  assert.match(source, /notebook\.linuxPreview/);
  assert.match(source, /notebook\.linuxCommit/);
  assert.match(catalog, /offline parser/);
  assert.match(catalog, /does not use SSH/);
  assert.match(catalog, /execute commands/);
  assert.match(source, /advisory/);
  assert.match(source, /not confirmed/);
  assert.match(source, /linuxTriageAnalysisResult/);
});

test("LogImport exposes Linux triage Evidence source type labels", () => {
  const source = readPageSource("LogImport.tsx");

  assert.match(source, /linux_processes:\s*"linux_processes"/);
  assert.match(source, /linux_network:\s*"linux_network"/);
  assert.match(source, /linux_cron:\s*"linux_cron"/);
  assert.match(source, /linux_systemd:\s*"linux_systemd"/);
});

test("LogImport exposes packet_capture PCAP import source type", () => {
  const source = readPageSource("LogImport.tsx");

  assert.match(source, /"packet_capture"/);
  assert.match(source, /packet_capture:\s*"packet_capture \(PCAP \/ PCAPNG\)"/);
});

test("LogImport exposes file_sample offline static-analysis source type", () => {
  const source = readPageSource("LogImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /"file_sample"/);
  assert.match(
    source,
    /file_sample:\s*"file_sample \(offline static analysis\)"/
  );
  assert.match(
    source,
    /const pasteSourceTypeOptions = useMemo\([\s\S]*value !== "file_sample"/
  );
  assert.match(source, /<Select options=\{pasteSourceTypeOptions\} \/>/);
  assert.match(source, /import\.sourceType\.fileSample/);
  assert.match(source, /import\.fileSampleHint/);
  assert.match(catalog, /file_sample（静态样本与 Authenticode 分析）/);
  assert.match(catalog, /file_sample \(static sample and Authenticode analysis\)/);
  assert.match(catalog, /样本不会被执行/);
  assert.match(catalog, /The sample is not executed/);
  assert.match(catalog, /valid 不表示文件安全，not_signed 也不表示文件恶意/);
  assert.match(
    catalog,
    /valid does not establish safety, and not_signed does not establish maliciousness/
  );
});

test("LogImport exposes archive_file safe ZIP inventory without Paste support", () => {
  const source = readPageSource("LogImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /"archive_file"/);
  assert.match(
    source,
    /archive_file:\s*"archive_file \(ZIP metadata inventory\)"/
  );
  assert.match(
    source,
    /const pasteSourceTypeOptions = useMemo\([\s\S]*value !== "archive_file"/
  );
  assert.match(source, /import\.sourceType\.archiveFile/);
  assert.match(source, /import\.archiveFileHint/);
  assert.match(
    catalog,
    /"import\.sourceType\.archiveFile":\s*"archive_file（ZIP 元数据清单）"/
  );
  assert.match(
    catalog,
    /"import\.sourceType\.archiveFile":\s*"archive_file \(ZIP metadata inventory\)"/
  );
  assert.match(catalog, /不会提取、执行或递归打开包内文件/);
  assert.match(catalog, /does not extract, execute, or recursively open members/);
});

test("LogImport exposes dns_log CSV JSONL source type including Paste", () => {
  const source = readPageSource("LogImport.tsx");

  assert.match(source, /"dns_log"/);
  assert.match(source, /dns_log:\s*"dns_log \(CSV \/ JSONL\)"/);
  assert.doesNotMatch(
    source,
    /const pasteSourceTypeOptions = useMemo\([\s\S]*value !== "dns_log"/
  );
});

test("InvestigationNotebook renders Case Evidence Bundle panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveCaseEvidenceBundle/);
  assert.match(source, /notebook\.bundleTitle/);
  assert.match(source, /notebook\.bundleExport/);
  assert.match(source, /manifest_only/);
  assert.match(source, /ZIP/);
  assert.match(catalog, /does not call an LLM/);
  assert.match(catalog, /confirmed fact/);
  assert.match(source, /evidenceBundleResult/);
});

test("InvestigationNotebook renders Case Evidence Bundle history inspector", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /listCaseEvidenceBundles/);
  assert.match(source, /caseEvidenceBundleDownloadUrl/);
  assert.match(source, /notebook\.bundleHistory/);
  assert.match(source, /notebook\.bundleStatus/);
  assert.match(source, /notebook\.previewManifestJson/);
  assert.match(source, /notebook\.previewManifestMd/);
  assert.match(source, /notebook\.downloadZip/);
  assert.match(source, /download_verifies_sha256/);
  assert.match(source, /openArtifact/);
  assert.match(source, /evidenceBundleListRequestRef/);
  assert.match(source, /evidenceBundleCaseRef/);
  assert.match(source, /evidenceBundleCaseRef\.current !== targetCaseId/);
  assert.match(source, /evidenceBundleListRequestRef\.current === requestId/);
});

test("InvestigationNotebook renders Case Archive export panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /exportCaseArchive/);
  assert.match(source, /notebook\.archiveTitle/);
  assert.match(source, /notebook\.archiveExport/);
  assert.match(catalog, /完整案件工作区归档/);
  assert.match(catalog, /does not call an LLM/);
  assert.match(catalog, /execute commands/);
  assert.match(catalog, /confirmed fact state/);
  assert.match(source, /caseArchiveExportResult/);
});

test("InvestigationNotebook renders Case Archive history list and downloads", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /listCaseArchives/);
  assert.match(source, /caseArchiveDownloadUrl/);
  assert.match(source, /notebook\.archiveHistory/);
  assert.match(source, /notebook\.downloadZip/);
  assert.match(source, /manifest\.json/);
  assert.match(source, /manifest\.md/);
  assert.match(source, /notebook\.archiveStatus/);
});

test("AI Console and Investigation Notebook expose Offline Handoff as a product path", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const notebookSource = readPageSource("InvestigationNotebook.tsx");

  assert.match(consoleSource, /InvestigationHandoffPanel/);
  assert.match(consoleSource, /compact/);
  assert.match(consoleSource, /activeRun && !activeRun\.terminal/);
  assert.match(consoleSource, /handoff\.waitForRunDescription/);
  assert.match(notebookSource, /InvestigationHandoffPanel/);
  assert.match(notebookSource, /caseId=\{notebook\.case_id\}/);
});

test("API client exposes deterministic Triage Correlation contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface TriageCorrelationRequest/);
  assert.match(source, /commit:\s*boolean/);
  assert.match(source, /export interface TriageCorrelationResponse/);
  assert.match(source, /matches:\s*TriageCorrelationMatch\[\]/);
  assert.match(source, /created_edge_ids:\s*string\[\]/);
  assert.match(source, /export async function runTriageCorrelation/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/triage-correlation/);
});

test("CaseGraph exposes preview and commit controls for Triage Correlation", () => {
  const source = readPageSource("CaseGraph.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /runTriageCorrelation/);
  assert.match(source, /correlationPreview/);
  assert.match(source, /graph\.runCorrelation/);
  assert.match(source, /graph\.commitCorrelation/);
  assert.match(catalog, /"graph\.runCorrelation": "执行 Triage Correlation"/);
  assert.match(source, /await loadCaseState\(state\.caseInfo\.case_id\)/);
});

test("API client exposes Evidence Traceability contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface EdgeTraceabilityResponse/);
  assert.match(source, /export interface EvidenceTraceabilityResponse/);
  assert.match(source, /export async function getEdgeTraceability/);
  assert.match(source, /export async function getEvidenceTraceability/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/traceability\/edges\/\$\{encodeURIComponent\(edgeId\)\}/);
});

test("InvestigationGraph exposes edge click traceability callback", () => {
  const source = readSource("components/InvestigationGraph.tsx");

  assert.match(source, /onEdgeTraceability\?: \(edgeId: string\) => void/);
  assert.match(source, /onEdgeClick=\{\(_, edge\) => onEdgeTraceability\?\.\(edge\.id\)\}/);
  assert.match(source, /edge\.edge_id\.startsWith\("EDGE-CORR-"\)/);
});

test("CaseGraph renders Traceability Drawer sections", () => {
  const source = readPageSource("CaseGraph.tsx");

  assert.match(source, /getEdgeTraceability/);
  assert.match(source, /graph\.traceabilityDrawer/);
  assert.match(source, /evidenceSearch\.confirmedFacts/);
  assert.match(source, /graph\.hypotheses/);
  assert.match(source, /graph\.deterministicExplanation/);
  assert.match(source, /Evidence ID/);
});

test("API client exposes deterministic Persistence Analysis contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface PersistenceAnalysisRequest/);
  assert.match(source, /export interface PersistenceAnalysisResponse/);
  assert.match(source, /matches:\s*PersistenceAnalysisMatch\[\]/);
  assert.match(source, /hypotheses:\s*PersistenceAnalysisHypothesis\[\]/);
  assert.match(source, /export async function runPersistenceAnalysis/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/persistence-analysis/);
});

test("CaseGraph exposes preview and commit controls for Persistence Analysis", () => {
  const source = readPageSource("CaseGraph.tsx");
  const graphComponent = readSource("components/InvestigationGraph.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /runPersistenceAnalysis/);
  assert.match(source, /persistencePreview/);
  assert.match(source, /graph\.runPersistence/);
  assert.match(source, /graph\.commitPersistence/);
  assert.match(source, /graph\.persistencePreview/);
  assert.match(source, /graph\.confirmedMatches/);
  assert.match(source, /graph\.hypotheses/);
  assert.match(source, /graph\.blockersTitle/);
  assert.match(source, /Evidence ID/);
  assert.match(catalog, /"graph\.commitPersistence": "Commit Persistence Graph"/);
  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
  assert.doesNotMatch(graphComponent, /[\u3400-\u9fff]/);
});

test("API client exposes deterministic Timeline contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseTimelineEvent/);
  assert.match(source, /export interface CaseTimelineResponse/);
  assert.match(source, /events:\s*CaseTimelineEvent\[\]/);
  assert.match(source, /total_events:\s*number/);
  assert.match(source, /export async function getCaseTimeline/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/timeline/);
});

test("API client exposes final report draft artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveFinalReportDraftResponse/);
  assert.match(source, /export async function saveFinalReportDraft/);
  assert.match(source, /reports\/final-draft/);
});

test("API client exposes final report DOCX artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveFinalReportDocxResponse/);
  assert.match(source, /size:\s*number/);
  assert.match(source, /export async function saveFinalReportDocx/);
  assert.match(source, /reports\/final-draft\/docx/);
});

test("API client exposes final report PDF artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveFinalReportPdfResponse/);
  assert.match(source, /size:\s*number/);
  assert.match(source, /export async function saveFinalReportPdf/);
  assert.match(source, /reports\/final-draft\/pdf/);
});

test("API client exposes audit log export artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveAuditLogExportResponse/);
  assert.match(source, /export async function saveAuditLogExport/);
  assert.match(source, /exports\/audit-log/);
});

test("AiProgress exposes Final Report Draft generation controls", () => {
  const source = readPageSource("AiProgress.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveFinalReportDraft/);
  assert.match(source, /finalDraftSaving/);
  assert.match(source, /finalDraftRelPath/);
  assert.match(source, /finalDraftMarkdown/);
  assert.match(source, /report\.generateDraft/);
  assert.match(catalog, /"report\.generateDraft": "生成 Final Report Draft"/);
});

test("AiProgress exposes Final Report DOCX export controls", () => {
  const source = readPageSource("AiProgress.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveFinalReportDocx/);
  assert.match(source, /docxExporting/);
  assert.match(source, /docxRelPath/);
  assert.match(source, /docxSha256/);
  assert.match(source, /report\.exportDocx/);
  assert.match(source, /report\.docxSaved/);
  assert.match(catalog, /"report\.exportDocx": "Export DOCX"/);
});

test("AiProgress exposes Final Report PDF export controls", () => {
  const source = readPageSource("AiProgress.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveFinalReportPdf/);
  assert.match(source, /pdfExporting/);
  assert.match(source, /pdfRelPath/);
  assert.match(source, /pdfSha256/);
  assert.match(source, /report\.exportPdf/);
  assert.match(source, /report\.pdfSaved/);
  assert.match(catalog, /"report\.exportPdf": "Export PDF"/);
  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
});

test("AiProgress clears PDF export state when case context changes", () => {
  const source = readPageSource("AiProgress.tsx");
  const effectSource = source.match(/useEffect\(\(\) => \{[\s\S]*?\}, \[caseId, latestProgressNote\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setPdfRelPath\(""\)/);
  assert.match(effectSource, /setPdfSha256\(""\)/);
});

test("AiProgress clears in-flight action state when case context changes", () => {
  const source = readPageSource("AiProgress.tsx");
  const effectSource = source.match(/useEffect\(\(\) => \{[\s\S]*?\}, \[caseId, latestProgressNote\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSaving\(false\)/);
  assert.match(effectSource, /setReviewSaving\(false\)/);
  assert.match(effectSource, /setFinalDraftSaving\(false\)/);
  assert.match(effectSource, /setDocxExporting\(false\)/);
  assert.match(effectSource, /setPdfExporting\(false\)/);
  assert.match(effectSource, /setActionLoading\(null\)/);
});

test("Case Delivery workspace composes existing trust consumers with case fencing", () => {
  const page = readPageSource("AiProgress.tsx");
  const context = readSource("state/CaseContext.tsx");
  const fencing = readSource("security/caseFencing.ts");
  const readiness = readSource("components/CaseDeliveryReadinessPanel.tsx");
  const handoff = readSource("components/InvestigationHandoffPanel.tsx");
  const review = readSource("components/ReviewDeliveryTrustPanel.tsx");
  const guidance = readSource("components/ResponseGuidancePanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(page, /getCaseDossier/);
  assert.match(page, /CaseDeliveryReadinessPanel/);
  assert.match(page, /ReviewDeliveryTrustPanel/);
  assert.match(page, /ResponseGuidancePanel/);
  assert.match(page, /InvestigationHandoffPanel/);
  assert.match(page, /activeCaseRef\.current !== targetCaseId/);
  assert.match(page, /payload\.case_id !== targetCaseId/);
  assert.match(page, /resolveHandoffGate/);
  assert.match(page, /onExported=\{handleHandoffExported\}/);
  assert.match(context, /latestProgressNote: \{ caseId: string; markdown: string \} \| null/);
  assert.match(context, /setLatestProgressNoteState\(\{[\s\S]*caseId: targetCaseId/);
  assert.match(fencing, /CaseIdentityMismatchError/);
  assert.match(fencing, /unknown_authority/);
  assert.match(review, /assertCaseIdentity/);
  assert.match(guidance, /assertCaseIdentity/);
  assert.match(page, /case-delivery-page/);
  assert.match(readiness, /normalizeStatus/);
  assert.match(readiness, /return "unavailable"/);
  assert.match(readiness, /onAction\(action\)/);
  assert.match(handoff, /openExportRequest/);
  assert.match(handoff, /consumedOpenRequestRef/);
  assert.match(handoff, /onExported\?\./);
  assert.match(handoff, /assertCaseIdentity/);
  assert.match(handoff, /explicit second click/);
  assert.match(catalog, /"report\.delivery\.title": "案件交付工作区"/);
  assert.match(catalog, /"report\.delivery\.title": "Case Delivery Workspace"/);
});

test("AI Console refreshes its central Dossier after a Handoff export", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  assert.match(consoleSource, /<InvestigationHandoffPanel[\s\S]*onExported=\{\(exportedCaseId\) =>/);
  assert.match(consoleSource, /activeCaseRef\.current !== exportedCaseId/);
  assert.match(consoleSource, /refreshDossier\(generation, exportedCaseId\)/);
});

test("Case Delivery blocks handoff while Dossier authority is unknown", () => {
  const page = readPageSource("AiProgress.tsx");
  const fencing = readSource("security/caseFencing.ts");
  const handoff = readSource("components/InvestigationHandoffPanel.tsx");

  assert.match(page, /disabled=\{!handoffGate\.enabled\}/);
  assert.match(page, /HANDOFF_GATE_REASON_KEYS\[handoffGate\.reason\]/);
  assert.match(fencing, /if \(loading\) return \{ enabled: false, reason: "loading" \}/);
  assert.match(fencing, /run\.authority !== TRUSTED_RUN_AUTHORITY/);
  assert.match(fencing, /dossier\.run_history_unavailable/);
  assert.match(fencing, /dossier\.authority\?\.run !== TRUSTED_RUN_AUTHORITY/);
  assert.match(fencing, /runStages\.length !== 1/);
  assert.match(fencing, /runStages\[0\]\.authority !== TRUSTED_RUN_AUTHORITY/);
  assert.match(handoff, /openExportRequest <= consumedOpenRequestRef\.current/);
  assert.match(handoff, /consumedOpenRequestRef\.current = openExportRequest;/);
});

test("Case Delivery actions remain explicit and never imply response execution", () => {
  const page = readPageSource("AiProgress.tsx");
  const readiness = readSource("components/CaseDeliveryReadinessPanel.tsx");

  assert.match(page, /saveInvestigationReview/);
  assert.match(page, /final_report_export/);
  assert.match(page, /message\.info\(t\("report\.delivery\.chooseFormat"\)\)/);
  assert.match(page, /report\.delivery\.notExecutedDescription/);
  assert.match(page, /export_investigation_handoff/);
  assert.match(readiness, /report\.delivery\.operatorReviewDescription/);
  assert.doesNotMatch(page, /resolveActionApproval/);
  assert.doesNotMatch(page, /executeResponseGuidance/);
});

test("Settings exposes Audit Log export controls", () => {
  const source = readPageSource("Settings.tsx");

  assert.match(source, /saveAuditLogExport/);
  assert.match(source, /auditExporting/);
  assert.match(source, /auditExportRelPaths/);
  assert.match(source, /settings\.exportAudit/);
});

test("Settings renders Case Archive restore upload panel", () => {
  const source = readPageSource("Settings.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /restoreCaseArchive/);
  assert.match(source, /settings\.selectArchive/);
  assert.match(source, /settings\.restoreArchive/);
  assert.match(source, /settings\.archiveOverwriteDenied/);
  assert.match(catalog, /"settings\.selectArchive": "Select Case Archive ZIP"/);
  assert.match(source, /caseArchiveRestoreResult/);
  assert.match(source, /caseArchiveRestoreResult\.path_rewrite_counts\.cases/);
  assert.match(source, /caseArchiveRestoreResult\.path_rewrite_counts\.evidence/);
  assert.match(source, /caseArchiveRestoreResult\.path_rewrite_counts\.commands/);
  assert.match(source, /caseArchiveRestoreResult\.audit\.action_type/);
});

test("Settings renders Offline Investigation Handoff restore states", () => {
  const source = readPageSource("Settings.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /restoreInvestigationHandoff/);
  assert.match(source, /currentError instanceof ApiRequestError/);
  assert.match(source, /currentError\.status === 409/);
  assert.match(source, /settings\.handoffRestoreConflict/);
  assert.match(source, /currentError\.status === 400/);
  assert.match(source, /settings\.handoffRestoreInvalid/);
  assert.match(source, /selectedHandoffFile/);
  assert.match(source, /handoffRestoring/);
  assert.match(source, /handoffRestoreResult/);
  assert.match(source, /settings\.selectHandoff/);
  assert.match(source, /settings\.restoreHandoff/);
  assert.match(source, /handoffRestoreResult\.path_rewrite_counts\.cases/);
  assert.match(source, /handoffRestoreResult\.path_rewrite_counts\.evidence/);
  assert.match(source, /handoffRestoreResult\.path_rewrite_counts\.commands/);
  assert.match(source, /handoffRestoreResult\.audit\.action_type/);
  assert.match(catalog, /same-version TraceUSB Handoff ZIP/);
  assert.match(catalog, /已有 Case ID 时拒绝覆盖/);
  assert.match(
    catalog,
    /"settings\.handoffRestoreConflict":\s*"The target Case ID already exists/
  );
  assert.match(
    catalog,
    /"settings\.handoffRestoreInvalid":\s*"The Handoff failed format or integrity validation/
  );
  assert.match(client, /export class ApiRequestError extends Error/);
  assert.match(client, /throw new ApiRequestError\(detail, response\.status, responseDetail\)/);
});

test("Settings renders First-Run Readiness panel", () => {
  const source = readPageSource("Settings.tsx");
  const presentation = readSource("i18n/readinessPresentation.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /getSystemReadiness/);
  assert.match(source, /settings\.readinessTitle/);
  assert.match(source, /settings\.readinessPackageManifest/);
  assert.match(source, /settings\.readinessRuntimeKind/);
  assert.match(source, /settings\.readinessConfigHygiene/);
  assert.match(source, /settings\.noKeyLeak/);
  assert.match(source, /settings\.readinessActionPolicy/);
  assert.match(source, /readiness\.action_policy\.profile/);
  assert.match(source, /readiness\.tshark_protocol_analysis/);
  assert.match(source, /settings\.readinessPcapHeader/);
  assert.match(source, /settings\.readinessPcapDeep/);
  assert.match(source, /prepare_tshark_toolpack\.ps1/);
  assert.match(source, /pcap\.status === "invalid"/);
  assert.match(catalog, /TraceUSB 不会静默联网下载/);
  assert.match(catalog, /TraceUSB never downloads it silently/);
  assert.match(source, /readiness\.registry_hive_analysis/);
  assert.match(source, /settings\.readinessRegistryStatus/);
  assert.match(source, /settings\.readinessRegistryNoRecovery/);
  assert.match(source, /prepare_registry_toolpack\.ps1/);
  assert.match(source, /registry\.status === "invalid"/);
  assert.match(catalog, /TraceUSB 不会使用 site-packages/);
  assert.match(catalog, /TraceUSB never uses site-packages/);
  assert.match(source, /readiness\.yara_x_scan/);
  assert.match(source, /settings\.readinessYaraXStatus/);
  assert.match(source, /settings\.readinessYaraXUnsigned/);
  assert.match(source, /prepare_yara_x_toolpack\.ps1/);
  assert.match(source, /yaraX\.status === "invalid"/);
  assert.match(catalog, /上游 yr\.exe 没有 Authenticode 签名/);
  assert.match(catalog, /upstream yr\.exe has no Authenticode signature/);
  assert.match(source, /settings\.readinessChecklistLabel/);
  assert.match(source, /settings\.readinessGuidanceLabel/);
  assert.match(source, /operator_guidance/);
  assert.match(source, /localizedReadinessGuidanceAction/);
  assert.match(presentation, /real_ssd_handoff_evidence/);
  assert.match(catalog, /REAL_SSD_HANDOFF_CHECKLIST\.md/);
  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
  assert.doesNotMatch(presentation, /[\u3400-\u9fff]/);
});

test("AI Console renders bounded deep PCAP Coverage without a safety verdict", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /PcapProtocolResultPanel/);
  assert.match(source, /call\.pcap_protocol_result/);
  assert.match(source, /coverage\.has_more/);
  assert.match(source, /coverage\.next_packet_start/);
  assert.match(source, /result\.limitations/);
  assert.match(source, /console\.tool\.pcapProtocol\.advisory/);
  assert.match(client, /traceusb\.pcap_protocol_console_result\.v1/);
  assert.match(catalog, /0 observation 也不能写成“未发现恶意流量”/);
  assert.match(catalog, /Zero observations must not be presented as no malicious traffic/);
});

test("AI Console renders bounded Windows host collection with Evidence gaps", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(source, /WindowsHostCollectionResultPanel/);
  assert.match(source, /call\.windows_host_collection_result/);
  assert.match(source, /coverage\.completed_collectors/);
  assert.match(source, /section\.source_command_evidence_id/);
  assert.match(source, /result\.collection_status === "partial"/);
  assert.match(source, /console\.tool\.windowsHost\.advisory/);
  assert.match(stylesSource, /\.console-windows-host-result/);
  assert.match(stylesSource, /\.console-host-section/);
  assert.match(
    client,
    /traceusb\.windows_host_collection_console_result\.v1/
  );
  assert.match(catalog, /console\.tool\.windowsHost\.partialAdvice/);
  assert.match(catalog, /采集成功、空结果和 PID 关联都不证明/);
  assert.match(catalog, /do not establish host safety, infection/);
});

test("AI Console renders bounded Windows persistence collection with bilingual Coverage", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const importSource = readPageSource("LogImport.tsx");
  const stylesSource = readSource("styles.css");

  assert.match(source, /WindowsPersistenceCollectionResultPanel/);
  assert.match(source, /call\.windows_persistence_collection_result/);
  assert.match(source, /coverage\.run_keys_loaded_hives_best_effort/);
  assert.match(source, /coverage\.wmi_namespace/);
  assert.match(source, /section\.command_audit_id/);
  assert.match(source, /result\.collection_status === "partial"/);
  assert.match(source, /console\.tool\.windowsPersistence\.advisory/);
  assert.match(
    client,
    /traceusb\.windows_persistence_collection_console_result\.v1/
  );
  assert.match(catalog, /Windows 持久化结构化采集/);
  assert.match(catalog, /Windows persistence structured collection/);
  assert.match(catalog, /不能证明不存在其他持久化机制/);
  assert.match(catalog, /does not prove that other persistence mechanisms are absent/);
  assert.match(importSource, /windows_wmi_persistence/);
  assert.match(importSource, /windows_persistence_collection_manifest/);
  assert.match(catalog, /import\.sourceType\.windowsWmiPersistence/);
  assert.match(catalog, /import\.sourceType\.windowsPersistenceManifest/);
  assert.match(stylesSource, /\.console-windows-persistence-result/);
  assert.match(stylesSource, /\.console-persistence-section/);
});

test("AI Console renders bounded Windows Authenticode verification without safety claims", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(source, /WindowsAuthenticodeResultPanel/);
  assert.match(source, /call\.windows_authenticode_result/);
  assert.match(source, /trust\?\.status === "valid"[\s\S]*\? "cyan"/);
  assert.match(source, /trust\?\.status === "not_signed"[\s\S]*\? "gold"/);
  assert.match(source, /trust\?\.status === "hash_mismatch"[\s\S]*\? "orange"/);
  assert.match(source, /coverage\.source_evidence_verified_before/);
  assert.match(source, /coverage\.source_evidence_verified_after/);
  assert.match(source, /console\.tool\.authenticode\.advisory/);
  assert.match(
    client,
    /traceusb\.windows_authenticode_console_result\.v1/
  );
  assert.match(client, /catalog_signature_checked/);
  assert.match(client, /external_lookup_performed:\s*false/);
  assert.match(client, /raw_payload_not_returned:\s*true/);
  assert.match(client, /host_path_not_returned:\s*true/);
  assert.match(catalog, /Windows Authenticode 离线验证/);
  assert.match(catalog, /Windows Authenticode offline verification/);
  assert.match(catalog, /valid 不表示文件安全/);
  assert.match(catalog, /valid does not establish file safety/);
  assert.match(catalog, /not_signed 也不表示文件恶意/);
  assert.match(catalog, /not_signed does not establish maliciousness/);
  assert.match(stylesSource, /\.console-authenticode-result/);
  assert.match(stylesSource, /\.console-authenticode-certificate-card/);
  assert.match(
    stylesSource,
    /\.console-authenticode-breakable[\s\S]*overflow-wrap:\s*anywhere/
  );
});

test("AI Console renders bounded bilingual image OCR observations without fact promotion", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const importSource = readPageSource("LogImport.tsx");
  const stylesSource = readSource("styles.css");

  assert.match(source, /ImageOcrResultPanel/);
  assert.match(source, /call\.image_ocr_result/);
  assert.match(source, /result\.text_chunks\.join\(""\)/);
  assert.match(source, /result\.lines\.slice\(0,\s*12\)/);
  assert.match(source, /result\.ioc_candidates\.slice\(0,\s*20\)/);
  assert.match(source, /coverage\.source_evidence_verified_before/);
  assert.match(source, /coverage\.source_evidence_verified_after/);
  assert.match(source, /normalizedErrorCode\.includes\("decode"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("resource"\)/);
  assert.match(source, /result\.status === "timed_out"/);
  assert.match(source, /result\.status === "cancelled"/);
  assert.match(source, /console\.tool\.imageOcr\.genericFailureHint/);
  assert.match(source, /console\.tool\.imageOcr\.iocReviewWarning/);
  assert.match(
    client,
    /traceusb\.image_ocr_console_result\.v1/
  );
  assert.match(client, /ocr_text_is_not_original_image_fact:\s*true/);
  assert.match(client, /ioc_candidates_are_ocr_derived:\s*true/);
  assert.match(client, /zero_text_is_not_absence_proof:\s*true/);
  assert.match(importSource, /"image_file"/);
  assert.match(
    importSource,
    /value !== "file_sample"[\s\S]*value !== "archive_file"[\s\S]*value !== "image_file"/
  );
  assert.match(catalog, /图片 OCR 识别/);
  assert.match(catalog, /Image OCR analysis/);
  assert.match(catalog, /这不证明原图没有可读或有意义的内容/);
  assert.match(catalog, /does not prove that the source image contains no readable/);
  assert.match(catalog, /图像解码或格式验证失败/);
  assert.match(catalog, /Image decoding or format validation failed/);
  assert.match(catalog, /不要把超时解释为原图没有文字/);
  assert.match(catalog, /Do not interpret a timeout as absence of text/);
  assert.match(catalog, /原始图片 Evidence、bytes 与 SHA256 仍是权威材料/);
  assert.match(catalog, /original image Evidence, bytes, and SHA256 remain authoritative/);
  assert.match(catalog, /import\.sourceType\.imageFile/);
  assert.match(catalog, /import\.imageFileHint/);
  assert.match(stylesSource, /\.console-image-ocr-result/);
  assert.match(stylesSource, /\.console-image-ocr-text-card[\s\S]*overflow:\s*auto/);
  assert.match(
    stylesSource,
    /\.console-image-ocr-breakable[\s\S]*overflow-wrap:\s*anywhere/
  );
});

test("AI Console renders bounded offline Registry Hive observations and recovery boundaries", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const importSource = readPageSource("LogImport.tsx");
  const stylesSource = readSource("styles.css");

  assert.match(source, /RegistryHiveResultPanel/);
  assert.match(source, /call\.registry_hive_result/);
  assert.match(source, /base_hive_may_be_stale_or_inconsistent/);
  assert.match(source, /result\.keys\.some\(\(item\) => !item\.found\)/);
  assert.match(source, /value\.data_sha256/);
  assert.match(source, /candidate\.key_path/);
  assert.match(source, /normalizedErrorCode\.includes\("pack_integrity"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("parse"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("memory"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("output"\)/);
  assert.match(source, /result\.status === "timed_out"/);
  assert.match(source, /result\.status === "cancelled"/);
  assert.match(source, /console\.tool\.registryHive\.dirtyWarningDescription/);
  assert.match(source, /console\.tool\.registryHive\.missingKeyWarning/);
  assert.match(source, /console\.tool\.registryHive\.coverageBoundary/);
  assert.match(
    client,
    /traceusb\.registry_hive_console_result\.v1/
  );
  assert.match(client, /transaction_logs_applied:\s*false/);
  assert.match(client, /raw_hive_not_returned:\s*true/);
  assert.match(client, /raw_binary_values_not_returned:\s*true/);
  assert.match(client, /missing_key_is_not_absence_proof:\s*true/);
  assert.match(importSource, /"registry_hive"/);
  assert.match(
    importSource,
    /value !== "image_file"[\s\S]*value !== "registry_hive"/
  );
  assert.match(catalog, /离线 Registry Hive 分析/);
  assert.match(catalog, /Offline Registry Hive analysis/);
  assert.match(catalog, /Base Hive 可能陈旧或不一致/);
  assert.match(catalog, /base Hive may be stale or inconsistent/i);
  assert.match(catalog, /Missing 只表示本次 exact key path/);
  assert.match(catalog, /Missing means only that this exact key path/);
  assert.match(catalog, /import\.sourceType\.registryHive/);
  assert.match(catalog, /import\.registryHiveHint/);
  assert.match(stylesSource, /\.console-registry-hive-result/);
  assert.match(
    stylesSource,
    /\.console-registry-hive-breakable[\s\S]*overflow-wrap:\s*anywhere/
  );
});

test("AI Console renders bounded YARA-X match and no-match observations without verdict promotion", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const importSource = readPageSource("LogImport.tsx");
  const stylesSource = readSource("styles.css");

  assert.match(source, /YaraXResultPanel/);
  assert.match(source, /call\.yara_x_result/);
  assert.match(source, /result\.matching_rule_count === 0/);
  assert.match(source, /rule\.identifier/);
  assert.match(source, /occurrence\.offset/);
  assert.match(source, /occurrence\.match_length/);
  assert.match(source, /result\.ruleset\.source\.revision/);
  assert.match(source, /result\.ruleset\.license\.expression/);
  assert.match(source, /normalizedErrorCode\.includes\("ruleset_pack"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("scan_failed"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("memory"\)/);
  assert.match(source, /normalizedErrorCode\.includes\("output"\)/);
  assert.match(source, /result\.status === "timed_out"/);
  assert.match(source, /result\.status === "cancelled"/);
  assert.match(source, /console\.tool\.yaraX\.noMatchBoundaryTitle/);
  assert.match(source, /console\.tool\.yaraX\.matchBoundaryTitle/);
  assert.match(client, /traceusb\.yara_x_console_result\.v1/);
  assert.match(client, /raw_sample_not_returned:\s*true/);
  assert.match(client, /raw_rules_not_returned:\s*true/);
  assert.match(client, /matched_bytes_not_returned:\s*true/);
  assert.match(client, /no_match_is_not_safety_or_absence_proof:\s*true/);
  assert.match(importSource, /"yara_ruleset"/);
  assert.match(
    importSource,
    /value !== "registry_hive"[\s\S]*value !== "yara_ruleset"/
  );
  assert.match(importSource, /YaraRulesetPreview/);
  assert.match(importSource, /preview\.rule_file_count/);
  assert.match(importSource, /compilePolicy\.imported_modules/);
  assert.match(catalog, /离线 YARA-X 样本扫描/);
  assert.match(catalog, /Offline YARA-X sample scan/);
  assert.match(catalog, /0 match 不是安全或历史缺失证明/);
  assert.match(catalog, /Zero matches do not prove safety or historical absence/);
  assert.match(catalog, /Rule match 不是恶意软件或感染判定/);
  assert.match(catalog, /A rule match is not a malware or infection verdict/);
  assert.match(catalog, /import\.sourceType\.yaraRuleset/);
  assert.match(catalog, /import\.yaraRulesetHint/);
  assert.match(stylesSource, /\.console-yara-x-result/);
  assert.match(stylesSource, /\.yara-ruleset-preview/);
  assert.match(
    stylesSource,
    /\.console-yara-x-breakable[\s\S]*overflow-wrap:\s*anywhere/
  );
});

test("AI Console renders bounded safe archive inventory without extraction claims", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const client = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const stylesSource = readSource("styles.css");

  assert.match(source, /SafeArchiveInventoryResultPanel/);
  assert.match(source, /call\.safe_archive_inventory_result/);
  assert.match(source, /archive\.unsafe_path_member_count/);
  assert.match(source, /archive\.collision_group_counts/);
  assert.match(source, /result\.extraction_policy\.blocked/);
  assert.match(source, /member\.normalized_path/);
  assert.match(source, /coverage\.members_truncated/);
  assert.match(source, /console\.tool\.safeArchive\.advisory/);
  assert.match(
    client,
    /traceusb\.safe_archive_inventory_console_result\.v2/
  );
  assert.match(catalog, /layout metadata，不读取或提取 member content/);
  assert.match(catalog, /layout metadata only and does not read or extract member content/);
  assert.match(source, /archive\.local_header_inconsistent_member_count/);
  assert.match(source, /coverage\.local_headers_consistent/);
  assert.match(source, /member\.local_header\.issues/);
  assert.match(stylesSource, /\.console-safe-archive-result/);
  assert.match(stylesSource, /\.console-archive-member-path/);
  assert.match(
    stylesSource,
    /\.console-archive-member-path[\s\S]*overflow-wrap:\s*anywhere/
  );
});

test("Settings clears Audit Log export paths when Active Case changes", () => {
  const source = readPageSource("Settings.tsx");
  const saveActiveCaseSource =
    source.match(/const saveActiveCase = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(saveActiveCaseSource, /setAuditExportRelPaths\(null\)/);
});

test("Dashboard renders Investigation Timeline controls", () => {
  const source = readPageSource("Dashboard.tsx");

  assert.match(source, /getCaseTimeline/);
  assert.match(source, /timelineLoading/);
  assert.match(source, /timelineError/);
  assert.match(source, /Investigation Timeline/);
  assert.match(source, /Evidence ID/);
  assert.match(source, /Evidence/);
  assert.match(source, /Command/);
  assert.match(source, /Audit/);
});

test("API client exposes Evidence Search contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface EvidenceSearchResponse/);
  assert.match(source, /export interface EvidenceSearchResult/);
  assert.match(source, /export async function searchEvidence/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/evidence\/search/);
  assert.match(source, /q:\s*string/);
  assert.match(source, /matched_fields:\s*string\[\]/);
  assert.match(source, /scan_summary/);
});

test("EvidenceSearch page renders search controls and traceability drawer", () => {
  const source = readPageSource("EvidenceSearch.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /searchEvidence/);
  assert.match(source, /getEvidenceTraceability/);
  assert.match(source, /useI18n/);
  assert.match(source, /evidenceSearch\.subtitle/);
  assert.match(source, /source_type/);
  assert.match(source, /matched_fields/);
  assert.match(source, /evidenceSearch\.rawSnippets/);
  assert.match(source, /evidenceSearch\.scanSummary/);
  assert.match(source, /evidenceSearch\.traceabilityDrawer/);
  assert.match(catalog, /搜索命中用于定位原始 Evidence/);
  assert.match(catalog, /Search matches locate raw Evidence/);
  assert.doesNotMatch(source, /[\u3400-\u9fff]/);
});

test("App mounts EvidenceSearch section", () => {
  const source = readSource("App.tsx");

  assert.match(source, /import EvidenceSearch from "\.\/pages\/EvidenceSearch"/);
  assert.match(source, /<EvidenceSearch \/>/);
});

test("API client exposes Field Mapping schema preview and apply contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export type MappingSourceType/);
  assert.match(source, /export type MappingTransformType/);
  assert.match(source, /export interface MappingTransformConfig/);
  assert.match(source, /export interface MappingTransformPreviewItem/);
  assert.match(source, /export interface MappingSourceSchema/);
  assert.match(source, /export interface MappingSchemaResponse/);
  assert.match(source, /export interface MappingRequest/);
  assert.match(source, /transforms:\s*Record<string,\s*MappingTransformConfig>/);
  assert.match(source, /export interface MappingPreviewResponse/);
  assert.match(source, /transform_preview:\s*MappingTransformPreviewItem\[\]/);
  assert.match(source, /transform_warnings:\s*MappingTransformWarning\[\]/);
  assert.match(source, /export interface MappingApplyResponse/);
  assert.match(source, /export async function getMappingSchema/);
  assert.match(source, /\/api\/imports\/mapping\/schema/);
  assert.match(source, /export async function previewFieldMapping/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/imports\/mapping\/preview/);
  assert.match(source, /export async function applyFieldMapping/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/imports\/mapping\/apply/);
});

test("API client exposes Header Assist mapping suggest contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface MappingSuggestRequest/);
  assert.match(source, /export interface MappingFieldSuggestion/);
  assert.match(source, /export interface MappingSourceTypeCandidate/);
  assert.match(source, /export interface MappingSuggestResponse/);
  assert.match(source, /export async function suggestFieldMapping/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/imports\/mapping\/suggest/);
});

test("API client exposes Scenario detail and Golden Verify contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface ScenarioFileEntry/);
  assert.match(source, /export interface ScenarioGoldenSummary/);
  assert.match(source, /export interface ScenarioDetailResponse/);
  assert.match(source, /export interface ScenarioVerifyRequest/);
  assert.match(source, /export interface ScenarioVerifyResponse/);
  assert.match(source, /export async function getScenarioDetail/);
  assert.match(source, /export async function verifyScenario/);
  assert.match(source, /\/api\/imports\/scenarios\/\$\{encodeURIComponent\(scenarioId\)\}/);
  assert.match(source, /\/api\/imports\/scenarios\/\$\{encodeURIComponent\(scenarioId\)\}\/verify/);
});

test("ScenarioImport renders Scenario Validation Workbench controls", () => {
  const source = readPageSource("ScenarioImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /getScenarioDetail/);
  assert.match(source, /verifyScenario/);
  assert.match(source, /Golden Verification/);
  assert.match(source, /ambiguous_downstream_hosts = PASS/);
  assert.match(source, /complex_cross_type_blocker/);
  assert.match(source, /synthetic lab/);
  assert.match(catalog, /multi-subnet/);
  assert.match(source, /web\/auth/);
  assert.match(source, /Linux triage/);
  assert.match(catalog, /hypothesis/);
  assert.match(catalog, /not confirmed/);
  assert.match(catalog, /不会写入当前 Active Case/);
  assert.match(source, /Verification Case/);
  assert.match(source, /evidence_lines/);
});

test("API client exposes Field Mapping template contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface MappingTemplateRequest/);
  assert.match(source, /export interface MappingTemplateRecord/);
  assert.match(source, /export interface MappingTemplateListResponse/);
  assert.match(source, /export async function saveMappingTemplate/);
  assert.match(source, /export async function listMappingTemplates/);
  assert.match(source, /export async function getMappingTemplate/);
  assert.match(source, /imports\/mapping\/templates/);
});

test("LogImport mounts minimal Field Mapping panel", () => {
  const source = readPageSource("LogImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /import FieldMappingPanel from "\.\.\/components\/FieldMappingPanel"/);
  assert.match(source, /import\.tab\.mapping/);
  assert.match(catalog, /字段映射 \/ Field Mapping/);
  assert.match(source, /<FieldMappingPanel \/>/);
});

test("API client exposes browser upload Evidence contract", () => {
  const source = readSource("api/client.ts");
  const uploadFunctionSource =
    source.match(/export async function uploadEvidence[\s\S]*?\n}/)?.[0] ?? "";

  assert.match(source, /export interface UploadEvidenceRequest/);
  assert.match(source, /file:\s*File/);
  assert.match(source, /export async function uploadEvidence/);
  assert.match(uploadFunctionSource, /new FormData\(\)/);
  assert.match(uploadFunctionSource, /\/api\/imports\/upload/);
  assert.doesNotMatch(uploadFunctionSource, /Content-Type/);
});

test("API client exposes ZIP Bundle Import contract", () => {
  const source = readSource("api/client.ts");
  const uploadFunctionSource =
    source.match(/export async function uploadBundleEvidence[\s\S]*?\n}/)?.[0] ?? "";

  assert.match(source, /export interface UploadBundleRequest/);
  assert.match(source, /export interface BundleImportResponse/);
  assert.match(source, /imported:\s*BundleImportedEntry\[\]/);
  assert.match(source, /skipped:\s*BundleSkippedEntry\[\]/);
  assert.match(source, /export async function uploadBundleEvidence/);
  assert.match(uploadFunctionSource, /new FormData\(\)/);
  assert.match(uploadFunctionSource, /\/api\/imports\/upload-bundle/);
  assert.doesNotMatch(uploadFunctionSource, /Content-Type/);
});

test("LogImport renders browser upload controls and copy", () => {
  const source = readPageSource("LogImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /uploadEvidence/);
  assert.match(source, /import\.tab\.upload/);
  assert.match(catalog, /浏览器上传 \/ Browser Upload/);
  assert.match(source, /<Upload/);
  assert.match(catalog, /上传并导入 Evidence/);
  assert.match(catalog, /不自动写 Graph \/ Task \/ confirmed fact/);
});

test("LogImport renders ZIP Bundle Import controls and result copy", () => {
  const source = readPageSource("LogImport.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /uploadBundleEvidence/);
  assert.match(source, /import\.tab\.bundle/);
  assert.match(catalog, /ZIP 包导入 \/ ZIP Bundle Import/);
  assert.match(catalog, /上传 ZIP 并导入 Evidence/);
  assert.match(source, /Bundle Manifest/);
  assert.match(catalog, /不自动写 Graph \/ Task \/ confirmed fact/);
});

test("LogImport clears selected upload file on Active Case change", () => {
  const source = readPageSource("LogImport.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?setSelectedUploadFile\(null\)[\s\S]*?\}, \[[^\]]*caseId[^\]]*\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedUploadFile\(null\)/);
  assert.match(effectSource, /setResult\(null\)/);
});

test("LogImport clears selected bundle file on Active Case change", () => {
  const source = readPageSource("LogImport.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?setSelectedBundleFile\(null\)[\s\S]*?\}, \[[^\]]*caseId[^\]]*\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedBundleFile\(null\)/);
  assert.match(effectSource, /setBundleResult\(null\)/);
});

test("LogImport does not render Field Mapping inside the narrow import control row", () => {
  const source = readPageSource("LogImport.tsx");
  const fieldMappingIndex = source.indexOf("<FieldMappingPanel />");
  const beforeFieldMapping = source.slice(0, fieldMappingIndex);
  const lastRowOpen = beforeFieldMapping.lastIndexOf("<Row");
  const lastRowClose = beforeFieldMapping.lastIndexOf("</Row>");

  assert.ok(fieldMappingIndex > -1);
  assert.ok(
    lastRowClose > lastRowOpen,
    "FieldMappingPanel should be rendered after the import form Row is closed"
  );
});

test("FieldMappingPanel exposes mapping workflow and derived artifact semantics", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /getMappingSchema/);
  assert.match(source, /getCaseEvidence/);
  assert.match(source, /previewFieldMapping/);
  assert.match(source, /applyFieldMapping/);
  assert.match(source, /Target Source Type/);
  assert.match(source, /mapping\.sourceEvidence/);
  assert.match(source, /timezone/);
  assert.match(source, /time_format/);
  assert.match(source, /Preview/);
  assert.match(source, /Apply Mapping/);
  assert.match(source, /missing_required_fields/);
  assert.match(source, /missing_source_columns/);
  assert.match(source, /Derived normalized CSV/);
  assert.match(catalog, /Mapping Profile/);
  assert.match(source, /Audit ID/);
  assert.match(catalog, /不会创建新的 EvidenceRecord/);
});

test("FieldMappingPanel exposes Generic Mapping Wizard transform controls", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /mapping\.title/);
  assert.match(catalog, /通用映射向导 \/ Generic Mapping Wizard/);
  assert.match(catalog, /not vendor-certified/);
  assert.match(source, /MappingTransformFormValue/);
  assert.match(source, /Transform Type/);
  assert.match(source, /regex_extract/);
  assert.match(source, /split_part/);
  assert.match(source, /merge/);
  assert.match(source, /value_map/);
  assert.match(source, /Transform Source Column/);
  assert.match(source, /Transform Source Columns/);
  assert.match(source, /Transform Preview Diff/);
  assert.match(source, /transform_preview/);
  assert.match(source, /transform_warnings/);
});

test("FieldMappingPanel buildMappingRequest carries transforms", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const buildRequestSource =
    source.match(/function buildMappingRequest\([\s\S]*?\r?\n}\r?\n\r?\nfunction buildMappingTemplateRequest/)?.[0] ?? "";

  assert.match(buildRequestSource, /buildTransformRequest/);
  assert.match(buildRequestSource, /transforms/);
});

test("FieldMappingPanel template save carries transforms without preview or apply", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const buildTemplateSource =
    source.match(/function buildMappingTemplateRequest\([\s\S]*?\r?\n}\r?\n\r?\nfunction sortEvidenceForMapping/)?.[0] ?? "";
  const applyTemplateSource =
    source.match(/const applySelectedTemplate = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(buildTemplateSource, /buildTransformRequest/);
  assert.match(buildTemplateSource, /transforms/);
  assert.match(applyTemplateSource, /transformConfigsToFormValues\(payload\.transforms\)/);
  assert.doesNotMatch(applyTemplateSource, /previewFieldMapping/);
  assert.doesNotMatch(applyTemplateSource, /applyFieldMapping/);
});

test("FieldMappingPanel exposes Header Assist deterministic prefill controls", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /suggestFieldMapping/);
  assert.match(source, /Header Assist/);
  assert.match(source, /mapping\.assistTitle/);
  assert.match(catalog, /确定性 Header 建议 \/ deterministic header suggestion/);
  assert.match(catalog, /仅预填表单，仍需 Preview 后手动 Apply Mapping/);
  assert.match(catalog, /Generic sample-backed; verified_vendor=false; not vendor-certified/);
  assert.match(source, /HeaderAssistResultView/);
});

test("FieldMappingPanel Header Assist only prefills and does not preview or apply", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const assistSource =
    source.match(/const runHeaderAssist = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(assistSource, /suggestFieldMapping/);
  assert.match(assistSource, /form\.setFieldsValue/);
  assert.match(assistSource, /setPreviewResult\(null\)/);
  assert.match(assistSource, /setApplyResult\(null\)/);
  assert.doesNotMatch(assistSource, /previewFieldMapping/);
  assert.doesNotMatch(assistSource, /applyFieldMapping/);
});

test("FieldMappingPanel renders separate control and result columns", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /<Row gutter=\{\[16, 16\]\}>/);
  assert.match(source, /<Col xs=\{24\} xl=\{9\}>/);
  assert.match(source, /<Col xs=\{24\} xl=\{15\}>/);
});

test("FieldMappingPanel clears mapping state when Active Case changes", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?void loadEvidenceForCase\(caseId\);[\s\S]*?void loadTemplatesForCase\(caseId\);[\s\S]*?\}, \[caseId, form, loadEvidenceForCase, loadTemplatesForCase\]\);/)?.[0] ?? "";

  assert.match(effectSource, /form\.resetFields\(\)/);
  assert.match(effectSource, /setPreviewResult\(null\)/);
  assert.match(effectSource, /setApplyResult\(null\)/);
  assert.match(effectSource, /setMappingError\(null\)/);
  assert.match(effectSource, /setEvidenceRows\(\[\]\)/);
});

test("FieldMappingPanel guards async responses against stale Active Case state", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /useRef/);
  assert.match(source, /activeCaseRef/);
  assert.match(source, /schemaRequestSeq/);
  assert.match(source, /evidenceRequestSeq/);
  assert.match(source, /previewRequestSeq/);
  assert.match(source, /applyRequestSeq/);
  assert.match(source, /activeCaseRef\.current !== requestCaseId/);
});

test("FieldMappingPanel disables apply for missing required or source columns", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /const applyDisabled =/);
  assert.match(source, /previewResult\.missing_required_fields\.length > 0/);
  assert.match(source, /previewResult\.missing_source_columns\.length > 0/);
  assert.match(source, /disabled=\{applyDisabled\}/);
});

test("FieldMappingPanel displays portable rel paths before abs paths", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyResultSource =
    source.match(/function MappingApplyResultView\([\s\S]*?\r?\n}\r?\n\r?\nfunction MappingValidationSummary/)?.[0] ?? "";

  const normalizedRelIndex = applyResultSource.indexOf("Normalized Rel Path");
  const profileRelIndex = applyResultSource.indexOf("Profile Rel Path");
  const normalizedAbsIndex = applyResultSource.indexOf("Normalized Abs Path");
  const profileAbsIndex = applyResultSource.indexOf("Profile Abs Path");

  assert.ok(normalizedRelIndex > -1);
  assert.ok(profileRelIndex > normalizedRelIndex);
  assert.ok(normalizedAbsIndex > profileRelIndex);
  assert.ok(profileAbsIndex > normalizedAbsIndex);
});

test("FieldMappingPanel visually prefers non-NAT CSV Evidence", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /isPreferredMappingCsvEvidence/);
  assert.match(source, /original_filename/);
  assert.match(source, /stored_rel_path/);
  assert.match(source, /natControlledTypes\.has\(row\.source_type\)/);
});

test("FieldMappingPanel exposes case-local template save and apply controls", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /saveMappingTemplate/);
  assert.match(source, /listMappingTemplates/);
  assert.match(source, /getMappingTemplate/);
  assert.match(source, /mapping\.applyTemplateTitle/);
  assert.match(source, /mapping\.saveTemplate/);
  assert.match(source, /Template Rel Path/);
  assert.match(source, /Template SHA256/);
  assert.match(catalog, /模板只会预填字段映射/);
});

test("FieldMappingPanel applying template only prefills and clears results", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyTemplateSource =
    source.match(/const applySelectedTemplate = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(applyTemplateSource, /getMappingTemplate/);
  assert.match(applyTemplateSource, /form\.setFieldsValue/);
  assert.match(applyTemplateSource, /setPreviewResult\(null\)/);
  assert.match(applyTemplateSource, /setApplyResult\(null\)/);
  assert.doesNotMatch(applyTemplateSource, /previewFieldMapping/);
  assert.doesNotMatch(applyTemplateSource, /applyFieldMapping/);
});

test("FieldMappingPanel clears template state when Active Case changes", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?void loadEvidenceForCase\(caseId\);[\s\S]*?void loadTemplatesForCase\(caseId\);[\s\S]*?\}, \[caseId, form, loadEvidenceForCase, loadTemplatesForCase\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setTemplateRows\(\[\]\)/);
  assert.match(effectSource, /setSelectedTemplateId\(undefined\)/);
  assert.match(effectSource, /setTemplateSaveResult\(null\)/);
});

test("API client exposes built-in generic mapping template contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface BuiltinMappingTemplateRecord/);
  assert.match(source, /source:\s*"builtin"/);
  assert.match(source, /kind:\s*"builtin_generic"/);
  assert.match(source, /verified_vendor:\s*false/);
  assert.match(source, /export async function listBuiltinMappingTemplates/);
  assert.match(source, /\/api\/imports\/mapping\/builtin-templates/);
});

test("FieldMappingPanel exposes built-in generic template controls and warning", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(source, /listBuiltinMappingTemplates/);
  assert.match(source, /mapping\.builtinTitle/);
  assert.match(catalog, /内置通用模板 \/ Built-in Generic Template/);
  assert.match(catalog, /非厂商认证|not verified vendor support/);
  assert.match(source, /builtinTemplateRows/);
  assert.match(source, /selectedBuiltinTemplateId/);
});

test("FieldMappingPanel applying built-in template only prefills and clears results", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyBuiltinSource =
    source.match(/const applySelectedBuiltinTemplate = \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(applyBuiltinSource, /form\.setFieldsValue/);
  assert.match(applyBuiltinSource, /setPreviewResult\(null\)/);
  assert.match(applyBuiltinSource, /setApplyResult\(null\)/);
  assert.doesNotMatch(applyBuiltinSource, /previewFieldMapping/);
  assert.doesNotMatch(applyBuiltinSource, /applyFieldMapping/);
});

test("FieldMappingPanel clears selected built-in template on Active Case change", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?void loadEvidenceForCase\(caseId\);[\s\S]*?void loadTemplatesForCase\(caseId\);[\s\S]*?\}, \[caseId, form, loadEvidenceForCase, loadTemplatesForCase\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedBuiltinTemplateId\(undefined\)/);
});

test("LogImport connects every useForm instance before case synchronization", () => {
  const source = readSource("pages/LogImport.tsx");

  assert.equal((source.match(/Form\.useForm</g) ?? []).length, 4);
  assert.equal((source.match(/forceRender:\s*true/g) ?? []).length, 4);
  assert.match(source, /bundleForm\.setFieldsValue/);
  assert.match(source, /uploadForm\.setFieldsValue/);
  assert.match(source, /pathForm\.setFieldsValue/);
  assert.match(source, /pasteForm\.setFieldsValue/);
});

test("InvestigationNotebook uses non-deprecated compact assume-year controls", () => {
  const source = readSource("pages/InvestigationNotebook.tsx");

  assert.equal((source.match(/<Space\.Compact>/g) ?? []).length, 2);
  assert.equal((source.match(/aria-label="assume_year"/g) ?? []).length, 2);
  assert.doesNotMatch(source, /addonBefore=/);
});

test("Vite uses real vendor splitting without hiding chunk warnings", () => {
  const source = readFileSync(join(srcDir, "..", "vite.config.ts"), "utf8");

  assert.match(source, /manualChunks:\s*splitVendorChunk/);
  assert.match(source, /app-investigation-console/);
  assert.match(source, /vendor-antd-workbench/);
  assert.match(source, /vendor-react/);
  assert.match(source, /vendor-graph/);
  assert.doesNotMatch(source, /chunkSizeWarningLimit/);
});

test("AI Console exposes audited bilingual Runtime cancellation and fail-closed recovery", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const clientSource = readSource("api/client.ts");
  const catalogSource = readSource("i18n/catalog.ts");

  assert.match(clientSource, /export interface AgentRunCancelResponse/);
  assert.match(clientSource, /export async function cancelAgentRun/);
  assert.match(consoleSource, /Modal\.confirm\(/);
  assert.match(consoleSource, /cancelAgentRun\(run\.run_id, caseId\)/);
  assert.match(consoleSource, /console\.runtime\.outcomeUnknownDescription/);
  assert.match(consoleSource, /!outcomeUnknown && !loading && !cancelling/);
  assert.match(catalogSource, /"console\.runtime\.cancelConfirmTitle"/);
  assert.match(catalogSource, /"console\.runtime\.cancelConfirmDescription"/);
  assert.match(catalogSource, /"console\.runtime\.outcomeUnknownDescription"/);
  assert.match(catalogSource, /Run 已中断/);
  assert.match(catalogSource, /Run interrupted/);
});

test("AI Investigation Console keeps the conversation-first workspace hierarchy", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const situationSource = readSource("components/CaseSituationBar.tsx");
  const beginnerSource = readSource("components/BeginnerInvestigationStart.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");
  const styles = readSource("styles.css");

  const chatHeaderIndex = source.indexOf('console-chat-toolbar');
  const composerIndex = source.indexOf('className="panel console-composer"');
  const workbenchIndex = source.indexOf('className="console-workbench-grid"');
  const situationIndex = source.indexOf("<CaseSituationBar");
  const supportingIndex = source.indexOf('className="console-supporting-inspectors"');

  assert.ok(chatHeaderIndex >= 0);
  assert.ok(composerIndex > chatHeaderIndex);
  assert.ok(workbenchIndex > composerIndex);
  assert.ok(situationIndex > workbenchIndex);
  assert.ok(supportingIndex > situationIndex);
  assert.match(source, /className="console-chat-header console-chat-toolbar"/);
  assert.match(source, /className="console-pending-inline"/);
  assert.match(source, /className="console-deferred-inspectors"/);
  assert.match(source, /className="console-message-stack"/);
  assert.match(source, /className="console-user-message"/);
  assert.match(source, /console-assistant-message/);
  assert.doesNotMatch(source, /console\.composer\.exampleMessage/);
  assert.doesNotMatch(source, /showCount/);
  assert.doesNotMatch(source, /<Typography\.Title level=\{2\}>\{t\("console\.chat\.title"\)\}/);
  assert.match(layoutSource, /isConversationWorkspace/);
  assert.match(layoutSource, /app-brand-name/);
  assert.match(source, /<Input\.TextArea[\s\S]*?className="console-input"/);
  assert.match(source, /maxLength=\{MAX_COMPOSER_DRAFT_LENGTH\}/);
  assert.match(source, /t\("console\.composer\.send"\)/);
  assert.match(source, /onPressEnter=\{\(event\) =>/);
  assert.match(source, /event\.nativeEvent\.isComposing/);
  assert.match(source, /<LazyBeginnerInvestigationStart/);
  assert.match(beginnerSource, /t\("console\.chat\.example1"\)/);
  assert.match(beginnerSource, /t\("console\.chat\.example2"\)/);
  assert.match(beginnerSource, /t\("console\.chat\.example3"\)/);
  assert.match(source, /className="console-turn-guidance console-turn-blockers"/);
  assert.match(source, /className="console-turn-guidance console-turn-suggestions"/);
  assert.match(source, /t\("console\.chat\.evidenceConfirmed"\)/);
  assert.match(source, /t\("console\.chat\.advisory"\)/);
  const detailsIndex = source.indexOf('className="console-turn-details"');
  assert.ok(source.indexOf('className="console-turn-guidance console-turn-blockers"') < detailsIndex);
  assert.ok(source.indexOf('className="console-turn-guidance console-turn-suggestions"') < detailsIndex);
  assert.match(source, /width="min\(560px, 100vw\)"/);
  assert.equal((source.match(/<details className="console-supporting-inspector">/g) ?? []).length, 6);
  assert.doesNotMatch(source, /<Collapse/);
  assert.match(styles, /\.case-situation-grid\s*\{[\s\S]*?grid-template-columns:\s*repeat\(6/);
  assert.match(styles, /\.case-situation-item\s*\{[\s\S]*?border-radius:\s*8px/);
  assert.match(situationSource, /isCurrentWorkspace/);
  assert.match(situationSource, /case-situation-item-static/);
  assert.match(styles, /\.console-chat-header\s*\{[\s\S]*?display:\s*flex/);
  assert.match(source, /className="console-action-drawer"/);
  assert.match(source, /t\("console\.chat\.attachmentButton"\)/);
  assert.match(readSource("components/AppLayout.tsx"), /className="advanced-workbench-drawer"/);
});

test("Conversation surface keeps runtime diagnostics detailed and trust semantics visible", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const runtimePanelIndex = source.indexOf("function RuntimeRunPanel");
  const runtimePanel = source.slice(runtimePanelIndex);

  assert.ok(runtimePanelIndex >= 0);
  assert.match(source, /<RuntimeRunPanel[\s\S]*?detailed=\{false\}/);
  assert.match(source, /<RuntimeRunPanel[\s\S]*?detailed[\s\S]*?onRetry=/);
  assert.match(runtimePanel, /!detailed[\s\S]*?run\.terminal[\s\S]*?return null/);
  assert.match(runtimePanel, /detailed && \([\s\S]*?console\.runtime\.runId/);
  assert.match(runtimePanel, /terminalFailure/);
  assert.match(runtimePanel, /console\.runtime\.failedTitle/);
  assert.match(runtimePanel, /console\.runtime\.outcomeUnknownTitle/);
  assert.match(catalog, /"console\.chat\.evidenceConfirmed"/);
  assert.match(catalog, /"console\.chat\.advisory"/);
  assert.match(catalog, /"console\.runtime\.compactTitle"/);
  assert.match(catalog, /"console\.runtime\.failedTitle"/);
});

test("Durable conversation timeline keeps terminal authority and newest-first context separate", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const timelineSource = readSource("components/AgentConversationTimeline.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.match(consoleSource, /AgentConversationTimeline/);
  assert.match(consoleSource, /import\("\.\.\/components\/AgentConversationTimeline"\)/);
  assert.match(consoleSource, /<LazyAgentConversationTimeline/);
  assert.match(consoleSource, /className="console-timeline-loading"/);
  assert.match(consoleSource, /latestTurnId=\{latestTurn\?\.turn_id \?\? null\}/);
  assert.match(consoleSource, /activeRun=\{activeRun\}/);
  assert.match(consoleSource, /const refreshHistorySummary = async/);
  const retryHistoryRecovery = consoleSource.match(
    /const retryHistoryRecovery = async \(\) => \{[\s\S]*?\n  \};/
  )?.[0] ?? "";
  assert.match(retryHistoryRecovery, /refreshHistorySummary\(generation, targetCaseId\)/);
  assert.match(retryHistoryRecovery, /isCurrentReadFence\(/);
  assert.match(retryHistoryRecovery, /result_status === "available"/);
  assert.match(retryHistoryRecovery, /mergeTurns\(current, restoredTurns\)/);
  assert.match(retryHistoryRecovery, /setSelectedTurnId/);
  assert.doesNotMatch(retryHistoryRecovery, /submit\(|sendAgentChat|create|resolve/);
  assert.match(
    consoleSource,
    /const refreshHistoryAfterMutation[\s\S]*?refreshHistorySummary\(generation, targetCaseId\)/
  );
  assert.match(consoleSource, /refreshHistoryAfterMutation\(generation, caseId\)/);
  assert.match(
    consoleSource,
    /requestGeneration\.current === generation &&[\s\S]*?activeCaseRef\.current === targetCaseId/
  );
  assert.match(consoleSource, /conversation_context:\s*turns\.slice\(0, 3\)\.map/);
  assert.match(consoleSource, /selectedTurn\.turn_id === latestTurn\?\.turn_id/);
  assert.match(consoleSource, /setSelectedTurnId\(turnId\);\s*openTaskDrawer\("overview"\)/);
  assert.match(timelineSource, /const chronologicalTurns = \[\.\.\.turns\]\.reverse\(\)/);
  assert.match(consoleSource, /result_status === "available"/);
  assert.match(timelineSource, /result_status === "outcome_unknown"/);
  assert.match(timelineSource, /result_status === "invalid"/);
  assert.match(timelineSource, /!activeRun\s*&&\s*activeHistoryRuns/);
  assert.match(timelineSource, /result_status/);
  assert.match(timelineSource, /isLatest && presentation\.followUpKeys\.length > 0/);
  assert.match(timelineSource, /onSuggestion\(t\(suggestionKey\)\)/);
  assert.match(timelineSource, /onSelectTurn\(turn\.turn_id\)/);
  assert.match(timelineSource, /historySummary\?\.truncated/);
  assert.match(timelineSource, /historyError/);
  assert.match(timelineSource, /SafeReadErrorNotice/);
  assert.match(timelineSource, /onRetryHistory/);
  assert.match(consoleSource, /onRetryHistory=\{\(\) => void retryHistoryRecovery\(\)\}/);
  assert.match(timelineSource, /console\.timeline\.historyErrorDescription/);
  assert.match(catalog, /"console\.timeline\.title": "调查对话时间线"/);
  assert.match(catalog, /"console\.timeline\.title": "Investigation conversation"/);
  assert.match(styles, /\.console-conversation-timeline/);
  assert.match(styles, /\.console-timeline-turn/);
  assert.match(styles, /\.console-timeline-turn \.console-user-message[\s\S]*min-width: 0/);
  assert.match(styles, /\.console-timeline-latest-guidance \.ant-btn[\s\S]*white-space: normal/);
  assert.match(styles, /\.console-drawer-turn-detail/);
  assert.match(styles, /\.console-turn-details-body\s*\{[\s\S]*?min-width:\s*0/);
  assert.match(styles, /\.console-turn-details-body\s+\.ant-space-item[\s\S]*?max-width:\s*100%/);
  assert.match(styles, /\.console-turn-technical-meta\s*\{[\s\S]*?width:\s*100%/);
  assert.match(styles, /\.console-turn-technical-meta \.ant-tag[\s\S]*?overflow-wrap:\s*anywhere/);
});

test("Durable conversation history cannot be invalidated by a concurrent submit", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");

  assert.match(consoleSource, /const runGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const historyLoadGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const historyReadyGenerationRef = useRef\(0\)/);
  assert.match(consoleSource, /const historyReadyCaseRef = useRef<string \| null>\(null\)/);
  assert.match(consoleSource, /const activeCaseRef = useRef\(caseId\)/);
  assert.match(
    consoleSource,
    /const historyReady =\s*!historyLoading[\s\S]*?historyReadyCaseRef\.current === caseId/
  );
  assert.match(consoleSource, /const runToken = runGeneration\.current \+ 1/);
  assert.match(consoleSource, /runGeneration\.current = runToken/);
  assert.match(consoleSource, /if \(\s*!historyReady \|\|\s*activeCaseRef\.current !== caseId/);
  assert.match(consoleSource, /setError\(t\("console\.timeline\.loading"\)\)/);
  assert.match(consoleSource, /setTurns\(\(current\) => mergeTurns\(current, restoredTurns\)\)/);
  assert.match(consoleSource, /historyLoadGeneration\.current === historyGeneration/);
  assert.match(
    consoleSource,
    /historyReadyGenerationRef\.current\s*===\s*historyLoadGeneration\.current/
  );
  assert.match(consoleSource, /historyReadyCaseRef\.current = caseId/);
  assert.match(consoleSource, /historyReadyGenerationRef\.current = historyGeneration/);
  assert.match(consoleSource, /markHistoryReady\(\);\s*const persistedItem/);
  assert.match(
    consoleSource,
    /return \(\) => \{\s*historyLoadGeneration\.current \+= 1/
  );
  assert.match(consoleSource, /runGeneration\.current !== runToken/);
  assert.match(consoleSource, /disabled=\{!historyReady \|\| attachmentIntakePending\}/);
  assert.match(
    consoleSource,
    /if \(!loading && historyReady && !attachmentIntakePending\)/
  );
  assert.match(consoleSource, /activeRun && !taskDrawerOpen/);
});

test("Workspace navigation is typed, policy-gated, and single-mounted", () => {
  const appSource = readSource("App.tsx");
  const layoutSource = readSource("components/AppLayout.tsx");
  const workspaceSource = readSource("state/WorkspaceContext.tsx");

  assert.match(appSource, /function ActiveWorkspace\(\{ workspace, caseId \}/);
  assert.match(appSource, /switch \(workspace\)/);
  assert.match(appSource, /<AIInvestigationConsole key=\{caseId\} \/>/);
  assert.match(appSource, /<WorkspaceProvider>/);
  assert.match(appSource, /isWorkspaceAvailable\(activeWorkspace/);
  assert.match(layoutSource, /selectedKeys=\{\[activeWorkspace\]\}/);
  assert.match(layoutSource, /handleWorkspaceOpen\(key as WorkspaceId\)/);
  assert.doesNotMatch(layoutSource, /scrollIntoView/);
  assert.match(workspaceSource, /export const WORKSPACE_IDS = \[/);
  assert.match(workspaceSource, /export function getAvailableWorkspaceIds/);
  assert.match(workspaceSource, /if \(!hasActiveCase\)/);
  assert.match(workspaceSource, /if \(!bootstrapCompleted\)/);
});

test("Composer drafts remain case-local, process-local, and bounded", () => {
  const source = readSource("state/ComposerDraftStore.ts");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const appSource = readSource("App.tsx");

  assert.match(source, /const MAX_DRAFTS = 32/);
  assert.match(source, /export const MAX_COMPOSER_DRAFT_LENGTH = 16_000/);
  assert.match(source, /const drafts = new Map<string, string>\(\)/);
  assert.match(source, /value\.slice\(0, MAX_COMPOSER_DRAFT_LENGTH\)/);
  const executableSource = source.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(executableSource, /localStorage|sessionStorage|indexedDB|cookie/i);
  assert.match(appSource, /<AIInvestigationConsole key=\{caseId\} \/>/);
  assert.match(consoleSource, /setComposerDraft\(caseId, input\)/);
  assert.match(consoleSource, /getComposerDraft\(caseId\)/);
});

test("Codex-like conversation surface renders safe Markdown and bounded activity groups", () => {
  const markdownSource = readSource("components/SafeMarkdown.tsx");
  const activitySource = readSource("components/AgentActivityGroup.tsx");
  const timelineSource = readSource("components/AgentConversationTimeline.tsx");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.match(markdownSource, /function safeExternalUrl/);
  assert.match(markdownSource, /parsed\.protocol === "https:"/);
  assert.match(markdownSource, /parsed\.protocol === "http:"/);
  assert.match(markdownSource, /parsed\.protocol === "mailto:"/);
  assert.match(markdownSource, /rel="noopener noreferrer"/);
  assert.doesNotMatch(markdownSource, /dangerouslySetInnerHTML/);
  assert.match(markdownSource, /safe-markdown-code-block/);
  assert.match(markdownSource, /safe-markdown-table-wrap/);
  assert.match(activitySource, /console-turn-activity/);
  assert.match(activitySource, /console-turn-activity-plan/);
  assert.match(activitySource, /console-turn-activity-tools/);
  assert.match(activitySource, /console-turn-activity-evidence/);
  assert.match(activitySource, /console-turn-activity-artifacts/);
  assert.match(activitySource, /console-turn-activity-confirmations/);
  assert.match(activitySource, /console-turn-activity-action-approvals/);
  assert.match(activitySource, /console-turn-activity-blockers/);
  assert.match(activitySource, /outcome_unknown/);
  assert.match(activitySource, /confirmation_request/);
  assert.match(activitySource, /source_run_id === runId/);
  assert.match(activitySource, /source_tool_call_id === call\.tool_call_id/);
  assert.match(activitySource, /item\.confirmation_id === requestId/);
  assert.match(activitySource, /item\.source_type === "runtime"/);
  assert.doesNotMatch(activitySource, /confirmation_request\?\.status === "pending"/);
  assert.doesNotMatch(activitySource, /resolveAgentConfirmation|resolveActionApproval|onResolve/);
  assert.match(catalog, /approved does not mean executed/);
  assert.match(timelineSource, /<SafeMarkdown value=\{turn\.assistant_message\}/);
  assert.match(timelineSource, /<AgentActivityGroup[\s\S]*?confirmations=\{confirmations\}/);
  assert.match(timelineSource, /<AgentActivityGroup[\s\S]*?actionApprovals=\{actionApprovals\}/);
  assert.match(consoleSource, /<SafeMarkdown value=\{turn\.assistant_message\}/);
  assert.match(consoleSource, /confirmationAuthorityState/);
  assert.match(consoleSource, /actionApprovalAuthorityState/);
  assert.match(catalog, /"console\.timeline\.activity\.confirmations":/);
  assert.match(catalog, /"console\.timeline\.activity\.actionApprovals":/);
  assert.match(catalog, /Linked Evidence/);
  assert.match(catalog, /"console\.timeline\.activity\.plan": "调查计划"/);
  assert.match(catalog, /"console\.timeline\.activity\.plan": "Investigation plan"/);
  assert.match(catalog, /"console\.timeline\.activity\.approvalsDescription":/);
  assert.match(styles, /\.safe-markdown\s*\{/);
  assert.match(styles, /\.console-turn-activity-group\s*\{/);
  assert.match(styles, /\.console-turn-activity-command,\s*\.console-turn-activity-arguments/);
  assert.match(styles, /\.safe-markdown-table-wrap\s*\{/);
  assert.match(styles, /@media \(max-width: 760px\)/);
});

test("Runtime failure guidance stays bounded and never offers terminal retry", () => {
  const guidanceSource = readSource("components/RuntimeFailureGuidance.tsx");
  const timelineSource = readSource("components/AgentConversationTimeline.tsx");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const clientSource = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(guidanceSource, /traceusb\.agent_run_failure_guidance\.v1/);
  assert.match(guidanceSource, /automatic_retry/);
  assert.match(guidanceSource, /review_unknown_outcome/);
  assert.match(timelineSource, /<RuntimeFailureGuidance guidance=\{turn\.failure_guidance\}/);
  assert.match(timelineSource, /failureGuidance=\{item\.failure_guidance\}/);
  assert.match(consoleSource, /run\.terminal && \["failed", "planning_failed", "max_steps_reached"\]/);
  assert.match(consoleSource, /!run\.terminal && !outcomeUnknown/);
  assert.match(clientSource, /interface AgentFailureGuidance/);
  assert.match(clientSource, /failure_guidance\?: AgentFailureGuidance/);
  assert.match(catalog, /console\.failureGuidance\.outcomeUnknownTitle/);
  assert.match(catalog, /console\.failureGuidance\.next\.reviewRuntime/);
  const styles = readSource("styles.css");
  assert.match(styles, /\.console-turn-guidance \.ant-space\.ant-space-horizontal\s*\{[\s\S]*?flex-wrap:\s*wrap/);
  assert.match(styles, /\.console-turn-guidance \.ant-btn\s*\{[\s\S]*?overflow-wrap:\s*anywhere/);
  assert.match(styles, /\.console-turn-list \.ant-list-item-meta-title\s*\{[\s\S]*?white-space:\s*normal/);
});

test("Conversation attachment intake supports paste drop and bounded multi-file queue", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const clientSource = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.match(consoleSource, /type="file"[\s\S]*?multiple[\s\S]*?hidden/);
  assert.match(consoleSource, /onPaste=\{\(event\) => \{[\s\S]*?clipboardAttachmentFiles/);
  assert.match(
    consoleSource,
    /if \(!files\.length\) \{\s*return;\s*\}\s*event\.preventDefault\(\);\s*acceptAttachmentFiles/
  );
  assert.match(consoleSource, /dataTransfer\.items/);
  assert.match(consoleSource, /item\.kind === "file"/);
  assert.match(consoleSource, /onDragEnter=/);
  assert.match(consoleSource, /onDragOver=/);
  assert.match(consoleSource, /onDragLeave=/);
  assert.match(consoleSource, /onDrop=/);
  assert.match(consoleSource, /dropEffect = "copy"/);
  assert.match(consoleSource, /MAX_ATTACHMENT_FILES_PER_INTAKE = 8/);
  assert.match(consoleSource, /MAX_ATTACHMENT_FILE_BYTES = 100 \* 1024 \* 1024/);
  assert.match(consoleSource, /MAX_ATTACHMENT_INTAKE_BYTES = 256 \* 1024 \* 1024/);
  assert.match(consoleSource, /MAX_CONCURRENT_ATTACHMENT_UPLOADS = 2/);
  assert.match(consoleSource, /attachmentUploadQueueRef\.current\.shift\(\)/);
  assert.match(consoleSource, /evidenceBundleUploadActiveRef\.current/);
  assert.match(consoleSource, /uploadAgentAttachment\(item\.caseId, item\.file\)/);
  assert.match(consoleSource, /item\.generation !== attachmentGeneration\.current/);
  assert.match(consoleSource, /attachmentUploadQueueRef\.current = \[\]/);
  assert.match(consoleSource, /if \(attachmentIntakePending\)/);
  assert.match(consoleSource, /disabled=\{!historyReady \|\| attachmentIntakePending\}/);
  assert.match(consoleSource, /t\("console\.attachment\.defaultDraft"\)/);
  assert.match(clientSource, /fetch\("\/api\/agent\/attachments"/);
  assert.match(catalog, /"console\.attachment\.dropTitle"/);
  assert.match(catalog, /"console\.attachment\.failureRecovery"/);
  assert.match(styles, /\.console-composer-drop-overlay\s*\{/);
  assert.match(styles, /\.console-attachment-upload-queue/);
});

test("Conversation attachment intake requires explicit ZIP intent and preserves authority", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const intakeSource = readSource("components/ConversationAttachmentIntake.tsx");
  const clientSource = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");

  assert.match(intakeSource, /type ZipAttachmentIntent = "archive" \| "evidence_bundle" \| "yara_ruleset"/);
  assert.match(consoleSource, /validFiles\.filter\(isZipAttachment\)/);
  assert.match(consoleSource, /setPendingZipFiles/);
  assert.match(consoleSource, /<LazyZipAttachmentIntentModal/);
  assert.match(consoleSource, /lazy\(\(\) =>\s*import\("\.\.\/components\/ConversationAttachmentIntake"\)/);
  assert.match(intakeSource, /value="archive"/);
  assert.match(intakeSource, /value="evidence_bundle"/);
  assert.match(intakeSource, /value="yara_ruleset"/);
  assert.match(consoleSource, /zipAttachmentIntent === "evidence_bundle"/);
  assert.match(consoleSource, /enqueueAttachmentUploads\(\[file\], "evidence_bundle"\)/);
  assert.match(consoleSource, /uploadBundleEvidence\(\{/);
  assert.match(consoleSource, /source_type: "generic_log"/);
  assert.match(consoleSource, /zipIntent === "archive"/);
  assert.match(consoleSource, /zipIntent === "yara_ruleset"/);
  assert.match(clientSource, /fetch\("\/api\/imports\/upload-bundle"/);
  assert.match(catalog, /"console\.attachment\.zipIntentBoundary"/);
  assert.match(catalog, /不会只凭\.zip后缀猜测用途/);
  assert.match(catalog, /never guesses from the \.zip extension alone/);
});

test("Conversation materials are message-scoped durable refs rather than the full Case list", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const materialSource = readSource("components/ConversationMaterialSurfaces.tsx");
  const clientSource = readSource("api/client.ts");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.match(clientSource, /material_refs\?: AgentTurnMaterialRef\[\]/);
  assert.match(clientSource, /schema_version: "traceusb\.runtime_turn_materials\.v1"/);
  assert.match(consoleSource, /useState<TurnMaterialSelection\[\]>\(\[\]\)/);
  assert.match(consoleSource, /material_refs: dispatchedMaterials\.length/);
  assert.match(consoleSource, /setTurnMaterials\(\[\]\)/);
  assert.match(consoleSource, /mergeTurnMaterials\(current, \[attachmentTurnMaterial\(staged\)\]\)/);
  assert.match(consoleSource, /kind: "evidence" as const/);
  assert.match(consoleSource, /surface="current-turn"/);
  assert.match(consoleSource, /surface="case-selector"/);
  assert.match(consoleSource, /surface="turn-receipt"/);
  assert.doesNotMatch(consoleSource, /className="console-attachment-authority-list"/);
  assert.match(materialSource, /console-current-turn-materials/);
  assert.match(materialSource, /console\.attachment\.removeFromTurn/);
  assert.match(materialSource, /console\.attachment\.addToTurn/);
  assert.match(catalog, /Removing a ref does not delete/);
  assert.match(materialSource, /TurnMaterialReceipt/);
  assert.match(catalog, /"console\.attachment\.currentTurnTitle": "本次消息材料"/);
  assert.match(catalog, /"console\.attachment\.currentTurnTitle": "Materials for this message"/);
  assert.match(styles, /\.console-current-turn-material-list\s*\{[\s\S]*?max-height:\s*92px/);
  assert.match(
    styles,
    /@media \(max-width: 760px\)[\s\S]*?\.console-current-turn-material-list\s*\{[\s\S]*?overflow-x:\s*auto;[\s\S]*?flex-wrap:\s*nowrap/
  );
});

test("Beginner investigation start preserves the durable objective and uses existing safe actions", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const beginnerSource = readSource("components/BeginnerInvestigationStart.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.match(consoleSource, /lazy\(\s*\(\) => import\("\.\.\/components\/BeginnerInvestigationStart"\)/);
  assert.match(consoleSource, /investigationObjective=\{durableInvestigationObjective\}/);
  assert.match(consoleSource, /materialState=\{beginnerMaterialState\}/);
  assert.doesNotMatch(consoleSource, /materialCount=\{attachments\.length\}/);
  assert.doesNotMatch(beginnerSource, /onAddMaterials|console\.chat\.attachmentButton/);
  assert.match(
    consoleSource,
    /hideAction=\{showBeginnerStart && nextStepModel\.action\.kind === "add_materials"\}/
  );
  assert.match(consoleSource, /data-beginner-start=\{showBeginnerStart\}/);
  assert.match(consoleSource, /shouldShowBeginnerStart\([\s\S]*?beginnerStartMode,[\s\S]*?nextStepModel\.state/);
  assert.doesNotMatch(consoleSource, /<LazyBeginnerInvestigationStart[\s\S]{0,1000}submit\(/);
  assert.match(consoleSource, /ref=\{composerInputRef\}/);
  assert.match(consoleSource, /composerPanelRef\.current\?\.scrollIntoView/);
  assert.match(consoleSource, /prefers-reduced-motion: reduce/);
  assert.match(beginnerSource, /onUseObjective\(objective\)/);
  assert.match(beginnerSource, /onUsePrompt\(prompt\)/);
  assert.match(beginnerSource, /<ol className="console-beginner-steps">/);
  assert.match(beginnerSource, /aria-current=\{currentStep === 2 \? "step"/);
  assert.match(beginnerSource, /console\.beginner\.stepOptional/);
  assert.match(catalog, /材料是可选的/);
  assert.match(catalog, /Materials are optional/);
  assert.doesNotMatch(beginnerSource, /[\u3400-\u9fff]/);
  assert.match(catalog, /"console\.empty\.title": "第一次处理也没关系/);
  assert.match(catalog, /"console\.empty\.title": "New to incident investigation/);
  assert.match(beginnerSource, /t\("console\.boundary\.advisory"\)/);
  assert.match(beginnerSource, /t\("console\.boundary\.evidence"\)/);
  assert.match(styles, /\.console-beginner-steps\s*\{[\s\S]*?grid-template-columns:\s*repeat\(3/);
  assert.match(
    styles,
    /\.investigation-console\[data-beginner-start="true"\] \.console-composer\s*\{[\s\S]*?position:\s*static/
  );
  assert.match(
    styles,
    /@media \(max-width: 760px\)[\s\S]*?\.console-beginner-steps,[\s\S]*?grid-template-columns:\s*minmax\(0, 1fr\)/
  );
});

test("pending investigation objectives remain bound to the Active Case", () => {
  const { createPendingInvestigationObjective } = pendingObjectivePolicy;

  assert.deepEqual(
    createPendingInvestigationObjective("CASE-A", "CASE-A", "  investigate A  "),
    { caseId: "CASE-A", objective: "investigate A" }
  );
  assert.equal(
    createPendingInvestigationObjective("CASE-B", "CASE-A", "investigate A"),
    null
  );
  assert.equal(
    createPendingInvestigationObjective("CASE-A", "CASE-A", "   "),
    null
  );
});

test("objective prefill policy preserves draft priority and never crosses Cases", () => {
  const { deriveInvestigationObjectivePrefill } = objectivePrefillPolicy;
  const base = {
    caseId: "CASE-A",
    currentInput: "",
    pendingObjective: null,
    bootstrapObjective: "durable objective",
    historyLoading: false,
    historyError: false,
    hasExistingRun: false,
    alreadyHandled: false
  };

  assert.deepEqual(
    deriveInvestigationObjectivePrefill({
      ...base,
      pendingObjective: { caseId: "CASE-A", objective: "pending objective" }
    }),
    {
      nextInput: "pending objective",
      consumePending: true,
      markHandled: true
    }
  );
  assert.deepEqual(
    deriveInvestigationObjectivePrefill({
      ...base,
      currentInput: "existing draft",
      pendingObjective: { caseId: "CASE-A", objective: "pending objective" }
    }),
    { nextInput: null, consumePending: true, markHandled: true }
  );
  assert.deepEqual(
    deriveInvestigationObjectivePrefill(base),
    {
      nextInput: "durable objective",
      consumePending: false,
      markHandled: true
    }
  );
  assert.deepEqual(
    deriveInvestigationObjectivePrefill({
      ...base,
      pendingObjective: { caseId: "CASE-B", objective: "wrong Case" }
    }),
    {
      nextInput: "durable objective",
      consumePending: false,
      markHandled: true
    }
  );
});

test("beginner start policy defers to unresolved Run authority", () => {
  const { deriveBeginnerStartMode, shouldShowBeginnerStart } = beginnerInvestigationPolicy;
  const base = {
    caseId: "CASE-A",
    historyReady: true,
    historyError: false,
    turnCount: 0,
    activeRunCaseId: null,
    historyCaseId: "CASE-A",
    historyIntegrityStatus: "pass",
    runs: []
  };
  const run = {
    case_id: "CASE-A",
    terminal: true,
    result_status: "available"
  };

  assert.deepEqual(deriveBeginnerStartMode(base), { kind: "start" });
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "add_materials"), true);
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "select_case_material"), true);
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "start_with_materials"), true);
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "blocked"), false);
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "authority_review"), false);
  assert.equal(shouldShowBeginnerStart({ kind: "start" }, "operator_decision"), false);
  assert.deepEqual(
    deriveBeginnerStartMode({
      ...base,
      runs: [{ ...run, terminal: false, result_status: "not_terminal" }]
    }),
    { kind: "review_required", reason: "active_run" }
  );
  assert.deepEqual(
    deriveBeginnerStartMode({
      ...base,
      runs: [{ ...run, result_status: "outcome_unknown" }]
    }),
    { kind: "review_required", reason: "outcome_unknown" }
  );
  assert.deepEqual(
    deriveBeginnerStartMode({
      ...base,
      runs: [{ ...run, result_status: "invalid" }]
    }),
    { kind: "review_required", reason: "invalid_authority" }
  );
  assert.deepEqual(
    deriveBeginnerStartMode({ ...base, historyIntegrityStatus: "degraded" }),
    { kind: "review_required", reason: "invalid_authority" }
  );
  assert.deepEqual(
    deriveBeginnerStartMode({ ...base, historyError: true, historyCaseId: null }),
    { kind: "review_required", reason: "invalid_authority" }
  );
});

test("beginner material policy distinguishes Evidence, loading, and unsafe authority", () => {
  const { deriveBeginnerMaterialState } = beginnerInvestigationPolicy;
  const mission = { case_id: "CASE-A", coverage: { evidence_count: 0 } };
  const base = {
    caseId: "CASE-A",
    mission,
    missionLoading: false,
    missionError: false,
    attachments: [],
    attachmentLoading: false,
    attachmentError: false,
    attachmentIntakePending: false,
    turnMaterials: []
  };

  assert.deepEqual(deriveBeginnerMaterialState(base), {
    kind: "not_ready",
    reason: "empty"
  });
  assert.deepEqual(
    deriveBeginnerMaterialState({ ...base, missionLoading: true }),
    { kind: "loading" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1 } }
    }),
    { kind: "ready", concern: "none" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      attachments: [
        { case_id: "CASE-A", status: "outcome_unknown" }
      ]
    }),
    { kind: "not_ready", reason: "outcome_unknown" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({ ...base, attachmentError: true }),
    { kind: "not_ready", reason: "authority_unavailable" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      turnMaterials: [{ status: "evidence" }]
    }),
    { kind: "ready", concern: "none" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1 } },
      attachments: [{ case_id: "CASE-A", status: "outcome_unknown" }]
    }),
    { kind: "ready", concern: "outcome_unknown" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1 } },
      attachments: [{ case_id: "CASE-A", status: "invalid" }]
    }),
    { kind: "ready", concern: "invalid" }
  );
  assert.deepEqual(
    deriveBeginnerMaterialState({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1 } },
      missionError: true
    }),
    { kind: "not_ready", reason: "authority_unavailable" }
  );
});

test("investigation next-step projector is Case-fenced and review-first", () => {
  const { deriveInvestigationNextStep } = investigationNextStepPolicy;
  const mission = {
    case_id: "CASE-A",
    phase: "intake",
    status: "idle",
    run_summary: {
      active_count: 0,
      outcome_unknown_count: 0,
      history_integrity_status: "pass",
      invalid_count: 0
    },
    coverage: { evidence_count: 0, blocker_count: 0 },
    blockers: [],
    pending_confirmations: { count: 0, invalid_count: 0 },
    pending_approvals: { count: 0, invalid_count: 0, orphaned_count: 0 },
    next_actions: [{ action_type: "evidence_import" }],
    warnings: []
  };
  const history = {
    case_id: "CASE-A",
    total: 0,
    history_integrity_status: "pass",
    invalid_count: 0,
    runs: []
  };
  const base = {
    caseId: "CASE-A",
    refreshing: false,
    mission,
    missionLoading: false,
    missionError: false,
    history,
    historyLoading: false,
    historyError: false,
    historyReady: true,
    activeRun: null,
    attachments: [],
    attachmentLoading: false,
    attachmentError: false,
    attachmentIntakePending: false,
    findingsLoading: false,
    findingsError: false,
    hasSameRunAdvisoryFinding: false,
    selectedTurnMaterialCount: 0,
    pendingConfirmationCount: 0,
    confirmationAuthorityState: "available",
    pendingApprovalCount: 0,
    approvalAuthorityState: "available"
  };
  const run = {
    case_id: "CASE-A",
    run_id: "RUN-1",
    terminal: false,
    result_status: "not_terminal"
  };

  assert.deepEqual(deriveInvestigationNextStep(base), {
    phase: "intake",
    state: "add_materials",
    tone: "info",
    action: { kind: "add_materials" }
  });
  assert.equal(
    deriveInvestigationNextStep({ ...base, refreshing: true }).state,
    "loading"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, case_id: "CASE-B" }
    }).action,
    { kind: "refresh" }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      activeRun: { ...run, case_id: "CASE-B" }
    }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      attachments: [{ case_id: "CASE-B", status: "staged", evidence_id: "" }]
    }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({ ...base, historyError: true }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      findingsLoading: true,
      hasSameRunAdvisoryFinding: true
    }).state,
    "loading"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      findingsError: true,
      hasSameRunAdvisoryFinding: true
    }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      history: { ...history, history_integrity_status: "degraded" }
    }).state,
    "authority_review"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      history: { ...history, history_integrity_status: "degraded" }
    }).action,
    { kind: "open_details", target: "authority" }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      approvalAuthorityState: "degraded"
    }).state,
    "authority_review"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      history: {
        ...history,
        total: 1,
        runs: [{ ...run, terminal: true, result_status: "outcome_unknown" }]
      }
    }),
    {
      phase: "intake",
      state: "outcome_review",
      tone: "warning",
      action: { kind: "open_run", runId: "RUN-1" }
    }
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      activeRun: { ...run, terminal: true, result_status: "outcome_unknown" }
    }),
    {
      phase: "intake",
      state: "outcome_review",
      tone: "warning",
      action: { kind: "open_run", runId: "RUN-1" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      activeRun: {
        ...run,
        status: "interrupted",
        terminal: true,
        result_status: "not_available"
      }
    }).state,
    "outcome_review"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      activeRun: { ...run, terminal: true, result_status: "invalid" }
    }).state,
    "authority_review"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      activeRun: run,
      pendingApprovalCount: 1
    }).state,
    "operator_decision"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      activeRun: run,
      pendingApprovalCount: 1
    }).action,
    { kind: "open_details", target: "decision" }
  );
  assert.deepEqual(
    deriveInvestigationNextStep({ ...base, activeRun: run }).action,
    { kind: "open_run", runId: "RUN-1" }
  );
  assert.deepEqual(
    deriveInvestigationNextStep({ ...base, attachmentIntakePending: true }),
    {
      phase: "intake",
      state: "material_processing",
      tone: "info",
      action: { kind: "none" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      attachments: [{ case_id: "CASE-A", status: "importing", evidence_id: "" }]
    }).state,
    "material_processing"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      mission: {
        ...mission,
        status: "blocked",
        coverage: { evidence_count: 1, blocker_count: 1 },
        blockers: [
          {
            type: "task_blocker",
            severity: "blocked",
            task_id: "TASK-1",
            title: "Need sign-in logs",
            message: "The matching time window is missing",
            evidence_ids: []
          }
        ]
      }
    }),
    {
      phase: "intake",
      state: "blocked",
      tone: "warning",
      action: { kind: "open_details", target: "blocker" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      attachments: [{ case_id: "CASE-A", status: "imported", evidence_id: "EV-1" }]
    }).state,
    "projection_unavailable"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      attachments: [{ case_id: "CASE-A", status: "staged", evidence_id: "" }]
    }),
    {
      phase: "intake",
      state: "select_case_material",
      tone: "info",
      action: { kind: "open_details", target: "materials" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 2, blocker_count: 0 } },
      history: { ...history, total: 1 },
      attachments: [{ case_id: "CASE-A", status: "staged", evidence_id: "" }],
      selectedTurnMaterialCount: 1
    }).state,
    "start_with_materials"
  );
  const resultContinuation = {
    ...base,
    mission: {
      ...mission,
      phase: "conclusion",
      coverage: { evidence_count: 1, blocker_count: 0 },
      next_actions: [{ action_type: "review_or_archive" }]
    },
    history: { ...history, total: 1 },
    hasSameRunAdvisoryFinding: true
  };
  assert.deepEqual(deriveInvestigationNextStep(resultContinuation), {
    phase: "conclusion",
    state: "verify_pending_findings",
    tone: "info",
    action: { kind: "add_materials" }
  });
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...resultContinuation,
      attachments: [{ case_id: "CASE-A", status: "staged", evidence_id: "" }],
      selectedTurnMaterialCount: 1
    }),
    {
      phase: "conclusion",
      state: "continue_with_materials",
      tone: "info",
      action: { kind: "focus_composer" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...resultContinuation,
      selectedTurnMaterialCount: 9
    }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...resultContinuation,
      mission: {
        ...resultContinuation.mission,
        status: "blocked",
        coverage: { evidence_count: 1, blocker_count: 1 },
        blockers: [
          {
            type: "task_blocker",
            severity: "blocked",
            task_id: "TASK-2",
            title: "Need logs",
            message: "Missing time window",
            evidence_ids: []
          }
        ]
      },
      selectedTurnMaterialCount: 1
    }).state,
    "blocked"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...resultContinuation,
      mission: {
        ...resultContinuation.mission,
        status: "blocked",
        coverage: { evidence_count: 1, blocker_count: 1 },
        blockers: [
          {
            type: "task_blocker",
            severity: "blocked",
            task_id: "TASK-3",
            title: "Need logs",
            message: "Missing time window",
            evidence_ids: []
          }
        ]
      },
      selectedTurnMaterialCount: 9
    }).state,
    "blocked"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      attachments: [{ case_id: "CASE-A", status: "invalid", evidence_id: "" }]
    }).state,
    "authority_review"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1, blocker_count: 0 } },
      history: { ...history, total: 1 },
      attachments: [{ case_id: "CASE-A", status: "outcome_unknown", evidence_id: "" }]
    }).state,
    "outcome_review"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1, blocker_count: 0 } },
      history: { ...history, total: 1 },
      attachments: [{ case_id: "CASE-A", status: "invalid", evidence_id: "" }]
    }).state,
    "authority_review"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, coverage: { evidence_count: 1, blocker_count: 0 } }
    }).state,
    "start_with_evidence"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      mission: {
        ...mission,
        phase: "delivery",
        status: "completed",
        coverage: { evidence_count: 1, blocker_count: 0 }
      },
      history: { ...history, total: 1 }
    }),
    {
      phase: "delivery",
      state: "delivery_review",
      tone: "info",
      action: { kind: "open_details", target: "delivery" }
    }
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: {
        ...mission,
        phase: "delivery",
        status: "completed",
        coverage: { evidence_count: 0, blocker_count: 0 }
      },
      history: { ...history, total: 1 },
      attachments: [{ case_id: "CASE-A", status: "imported", evidence_id: "EV-1" }]
    }).state,
    "projection_unavailable"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: { ...mission, phase: "delivery", status: "completed" }
    }).state,
    "add_materials"
  );
  assert.equal(
    deriveInvestigationNextStep({
      ...base,
      mission: {
        ...mission,
        phase: "delivery",
        status: "completed",
        coverage: { evidence_count: 1, blocker_count: 0 }
      }
    }).state,
    "start_with_evidence"
  );
  assert.deepEqual(
    deriveInvestigationNextStep({
      ...base,
      mission: {
        ...mission,
        phase: "correlation",
        coverage: { evidence_count: 1, blocker_count: 0 },
        next_actions: [{ action_type: "unknown_future_action" }]
      },
      history: { ...history, total: 1 }
    }).action,
    { kind: "open_details", target: "overview" }
  );
});

test("beginner recovery presentation hides raw errors and explains action policy", () => {
  const { deriveActionPolicyPresentation } = actionPolicyPresentationPolicy;
  const { safeReadDiagnostic } = recoveryPresentationPolicy;

  assert.deepEqual(deriveActionPolicyPresentation("prototype_full_access"), {
    kind: "direct_system_actions",
    labelKey: "console.policy.directSystemActions",
    descriptionKey: "console.policy.directSystemActionsDescription",
    tone: "warning"
  });
  assert.equal(
    deriveActionPolicyPresentation("commercial_5a").kind,
    "confirm_high_risk_actions"
  );
  assert.equal(deriveActionPolicyPresentation("future_profile").kind, "unknown");
  assert.equal(
    safeReadDiagnostic("agent run history request failed: 500 C:\\secret\\case.db"),
    "read_failed_http_500"
  );
  assert.equal(
    safeReadDiagnostic("Case identity does not match the active case"),
    "read_case_identity_mismatch"
  );
  assert.equal(safeReadDiagnostic("provider secret=must-not-leak"), "read_failed");
});

test("beginner Turn presentation is field-derived, fail-closed, and never consumes raw suggestions", () => {
  const { deriveBeginnerTurnPresentation } = beginnerTurnPresentationPolicy;
  const source = readSource("components/beginnerTurnPresentation.ts");
  const timelineSource = readSource("components/AgentConversationTimeline.tsx");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const beginnerSource = readSource("components/BeginnerInvestigationStart.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");

  assert.deepEqual(
    deriveBeginnerTurnPresentation({
      confirmed_fact: false,
      evidence_refs: [],
      blockers: []
    }),
    {
      trust: "advisory",
      evidenceCount: 0,
      blockerCount: 0,
      blockers: [],
      followUpKeys: [
        "console.turnPresentation.followUp.missingMaterials",
        "console.turnPresentation.followUp.knownUnknown"
      ],
      recordSaved: false
    }
  );
  assert.deepEqual(
    deriveBeginnerTurnPresentation({
      confirmed_fact: true,
      evidence_refs: ["EV-1"],
      blockers: [],
      terminal_artifact: { rel_path: "artifacts/turn.json" }
    }),
    {
      trust: "confirmed",
      evidenceCount: 1,
      blockerCount: 0,
      blockers: [],
      followUpKeys: [
        "console.turnPresentation.followUp.explainEvidence",
        "console.turnPresentation.followUp.nextPriority"
      ],
      recordSaved: true
    }
  );
  assert.equal(
    deriveBeginnerTurnPresentation({
      confirmed_fact: true,
      evidence_refs: [],
      blockers: []
    }).trust,
    "advisory"
  );
  const blockers = deriveBeginnerTurnPresentation({
    confirmed_fact: false,
    evidence_refs: [],
    blockers: [
      { blocker_id: "BLOCKER-1", title: "customer_input_required" },
      { blocker_id: "future_internal_code" }
    ]
  }).blockers;
  assert.deepEqual(blockers[0], {
    sourceIndex: 0,
    titleKey: "console.turnPresentation.blocker.customerInput",
    descriptionKey: "console.turnPresentation.blocker.customerInputDescription",
    useSourceMessage: true
  });
  assert.deepEqual(blockers[1], {
    sourceIndex: 1,
    titleKey: "console.turnPresentation.blocker.unknown",
    descriptionKey: "console.turnPresentation.blocker.unknownDescription",
    useSourceMessage: false
  });

  assert.doesNotMatch(source, /next_suggestions|assistant_message|tool_calls/);
  assert.doesNotMatch(timelineSource, /turn\.next_suggestions/);
  assert.match(timelineSource, /deriveBeginnerTurnPresentation\(turn\)/);
  assert.match(timelineSource, /onSuggestion\(t\(suggestionKey\)\)/);
  assert.doesNotMatch(timelineSource, /onSuggestion\([\s\S]{0,80}submit\(/);
  assert.match(consoleSource, /data-conversation-first=\{conversationFirst \? "true" : "false"\}/);
  assert.match(
    consoleSource,
    /turns\.length > 0 \|\|[\s\S]{0,80}?activeRun \|\|[\s\S]{0,80}?loading \|\|[\s\S]{0,120}?pendingActionApprovals\.length > 0 \|\|[\s\S]{0,120}?pendingConfirmations\.length > 0/
  );
  assert.match(consoleSource, /!nextStepOwnsMaterialAction && \(/);
  assert.doesNotMatch(beginnerSource, /onAddMaterials|attachmentButton/);
  assert.match(
    styles,
    /data-conversation-first="true"\] \.console-workbench-grid\s*\{\s*order:\s*4;/
  );
  assert.match(
    styles,
    /data-conversation-first="true"\] \.console-composer\s*\{\s*order:\s*5;[\s\S]*?position:\s*static;[\s\S]*?bottom:\s*auto;/
  );
  assert.match(styles, /data-conversation-first="true"[\s\S]{0,180}console-timeline-description[\s\S]{0,60}display:\s*none/);
  assert.match(
    styles,
    /@media \(max-width: 760px\)[\s\S]*?data-conversation-first="true"\] \.console-timeline-heading\s*\{\s*display:\s*none;/
  );
  assert.match(catalog, /"console\.timeline\.artifactReady": "本轮记录已保存"/);
  assert.match(catalog, /"console\.timeline\.artifactReady": "Turn record saved"/);
  assert.match(catalog, /尚未引用可核验材料/);
  assert.match(catalog, /No verifiable material is cited yet/);
  assert.match(catalog, /下一句可以这样问/);
  assert.match(catalog, /A useful next question/);
});

test("latest Turn presents same-Run verified Findings without upgrading the narrative", () => {
  const { deriveBeginnerEvidenceResult } = beginnerEvidenceResultPolicy;
  const policySource = readSource("components/beginnerEvidenceResult.ts");
  const summarySource = readSource("components/BeginnerEvidenceResultSummary.tsx");
  const timelineSource = readSource("components/AgentConversationTimeline.tsx");
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");
  const empty = {
    confirmed: [],
    advisory: [],
    confirmedOverflow: 0,
    advisoryOverflow: 0
  };
  const finding = (
    id,
    {
      caseId = "CASE-1",
      runId = "RUN-1",
      confirmed = false,
      advisory = true,
      evidence = ["EV-1"],
      text = `Finding ${id}`
    } = {}
  ) => ({
    finding_id: id,
    text,
    evidence_refs: evidence,
    confirmed_fact: confirmed,
    advisory,
    authority: { case_id: caseId, run_id: runId }
  });
  const project = (findings, evidence = []) =>
    deriveBeginnerEvidenceResult({
      caseId: "CASE-1",
      turnCaseId: "CASE-1",
      runId: "RUN-1",
      findings: { case_id: "CASE-1", findings },
      evidence
    });

  const mixed = project(
    [
      finding("F-CONFIRMED", { confirmed: true, advisory: false }),
      finding("F-ADVISORY")
    ],
    [
      {
        case_id: "CASE-1",
        evidence_id: "EV-1",
        original_filename: "login-events.csv"
      }
    ]
  );
  assert.deepEqual(mixed, {
    confirmed: [
      {
        findingId: "F-CONFIRMED",
        text: "Finding F-CONFIRMED",
        evidence: [{ evidenceId: "EV-1", filename: "login-events.csv" }]
      }
    ],
    advisory: [
      {
        findingId: "F-ADVISORY",
        text: "Finding F-ADVISORY",
        evidence: [{ evidenceId: "EV-1", filename: "login-events.csv" }]
      }
    ],
    confirmedOverflow: 0,
    advisoryOverflow: 0
  });

  assert.deepEqual(
    deriveBeginnerEvidenceResult({
      caseId: "CASE-1",
      turnCaseId: "CASE-2",
      runId: "RUN-1",
      findings: { case_id: "CASE-1", findings: [finding("F-1")] },
      evidence: []
    }),
    empty
  );
  assert.deepEqual(
    deriveBeginnerEvidenceResult({
      caseId: "CASE-1",
      turnCaseId: "CASE-1",
      runId: null,
      findings: { case_id: "CASE-1", findings: [finding("F-1")] },
      evidence: []
    }),
    empty
  );
  assert.deepEqual(
    project([finding("F-CROSS-RUN", { runId: "RUN-2" })]),
    empty
  );
  assert.deepEqual(
    deriveBeginnerEvidenceResult({
      caseId: "CASE-1",
      turnCaseId: "CASE-1",
      runId: "RUN-1",
      findings: { case_id: "CASE-2", findings: [] },
      evidence: []
    }),
    empty
  );

  const invalid = project([
    finding("F-BOTH", { confirmed: true, advisory: true }),
    finding("F-NEITHER", { confirmed: false, advisory: false }),
    finding("F-NO-EVIDENCE", {
      confirmed: true,
      advisory: false,
      evidence: []
    })
  ]);
  assert.deepEqual(invalid, empty);

  const missingEvidenceAuthority = project([
    finding("F-CONFIRMED", { confirmed: true, advisory: false }),
    finding("F-ADVISORY")
  ]);
  assert.deepEqual(missingEvidenceAuthority, {
    confirmed: [],
    advisory: [
      {
        findingId: "F-ADVISORY",
        text: "Finding F-ADVISORY",
        evidence: []
      }
    ],
    confirmedOverflow: 0,
    advisoryOverflow: 0
  });

  assert.deepEqual(
    project(
      [finding("F-CROSS-EVIDENCE", { confirmed: true, advisory: false })],
      [
        {
          case_id: "CASE-2",
          evidence_id: "EV-1",
          original_filename: "wrong-case.log"
        }
      ]
    ),
    empty
  );

  const invalidFilename = project(
    [finding("F-FALLBACK", { confirmed: true, advisory: false })],
    [
      {
        case_id: "CASE-1",
        evidence_id: "EV-1",
        original_filename: "folder\\fallback.log"
      }
    ]
  );
  assert.deepEqual(invalidFilename.confirmed[0].evidence, [
    { evidenceId: "EV-1", filename: null }
  ]);

  const ambiguousNames = project(
    [
      finding("F-1", { evidence: ["EV-1", "EV-2", "EV-3"] })
    ],
    [
      { case_id: "CASE-1", evidence_id: "EV-1", original_filename: "first.log" },
      {
        case_id: "CASE-1",
        evidence_id: "EV-1",
        original_filename: "duplicate.log"
      },
      {
        case_id: "CASE-1",
        evidence_id: "EV-2",
        original_filename: "folder\\second.log"
      },
      { case_id: "CASE-1", evidence_id: "EV-3", original_filename: "third.log" }
    ]
  );
  assert.deepEqual(
    ambiguousNames.advisory[0].evidence.map((item) => item.filename),
    [null, null, "third.log"]
  );

  const overflow = project(
    [1, 2, 3, 4].map((index) =>
      finding(`F-${index}`, {
        confirmed: true,
        advisory: false,
        evidence: [`EV-${index}`]
      })
    ),
    [1, 2, 3, 4].map((index) => ({
      case_id: "CASE-1",
      evidence_id: `EV-${index}`,
      original_filename: `evidence-${index}.log`
    }))
  );
  assert.deepEqual(
    overflow.confirmed.map((item) => item.findingId),
    ["F-1", "F-2", "F-3"]
  );
  assert.equal(overflow.confirmedOverflow, 1);

  const exactLongText = "x".repeat(4000);
  assert.equal(project([finding("F-LONG", { text: exactLongText })]).advisory[0].text, exactLongText);
  assert.deepEqual(project([finding("F-TOO-LONG", { text: `${exactLongText}x` })]), empty);

  assert.doesNotMatch(policySource, /assistant_message|next_suggestions|tool_calls/);
  assert.doesNotMatch(policySource, /stored_abs_path|stored_rel_path|sha256/);
  assert.match(timelineSource, /deriveBeginnerTurnPresentation\(turn\)/);
  assert.match(timelineSource, /turnCaseId:\s*turn\.case_id/);
  assert.match(timelineSource, /runId:\s*turn\.runtime_context\?\.run_id/);
  assert.match(timelineSource, /isLatest && \([\s\S]{0,160}<BeginnerEvidenceResultSummary/);
  assert.match(summarySource, /onOpenEvidence\(evidence\.evidenceId\)/);
  assert.doesNotMatch(summarySource, /submit\(|sendAgentChat|fetch\(/);
  assert.doesNotMatch(summarySource, /stored_abs_path|stored_rel_path|sha256|claim_id|tool_call_id/);
  assert.match(consoleSource, /getCaseEvidence\(targetCaseId\)/);
  assert.match(consoleSource, /Promise\.allSettled/);
  assert.match(consoleSource, /item\.case_id === targetCaseId/);
  assert.match(consoleSource, /evidenceAuthorityValid/);
  assert.match(consoleSource, /findingsReadGeneration/);
  assert.match(consoleSource, /isCurrentReadFence/);
  assert.match(consoleSource, /setFindingEvidenceMetadata\(\[\]\)/);
  assert.match(consoleSource, /onOpenEvidence=\{openFindingEvidence\}/);
  assert.match(catalog, /"console\.evidenceResult\.title": "本轮核验结果"/);
  assert.match(catalog, /"console\.evidenceResult\.title": "Verified results from this turn"/);
  assert.match(styles, /\.console-beginner-evidence-result/);
  assert.match(styles, /\.console-evidence-result-group\.is-confirmed/);
  assert.match(styles, /\.console-evidence-result-group\.is-advisory/);
});

test("beginner blocker continuation is closed, case-fenced, and no-auto-send", () => {
  const {
    appendBoundedComposerInstruction,
    deriveBeginnerBlockerContinuation,
    deriveBeginnerBlockerMaterialMode
  } = beginnerBlockerContinuationPolicy;
  assert.deepEqual(
    deriveBeginnerBlockerContinuation({
      type: "task_blocker",
      severity: "waiting_customer",
      task_id: "TASK-CUSTOMER-1",
      title: "  Security log\u0000  ",
      message: "  Need the matching 30-minute window.  "
    }),
    {
      taskId: "TASK-CUSTOMER-1",
      title: "Security log",
      message: "Need the matching 30-minute window."
    }
  );
  for (const blocker of [
    {
      type: "task_blocker",
      severity: "blocked",
      task_id: "TASK-GENERIC",
      title: "缺少日志"
    },
    {
      type: "task_blocker",
      severity: "waiting_authorization",
      task_id: "TASK-AUTH"
    },
    {
      type: "audit_blocker",
      severity: "waiting_customer",
      task_id: "TASK-AUDIT"
    },
    {
      type: "task_blocker",
      severity: "waiting_customer",
      task_id: ""
    },
    null
  ]) {
    assert.equal(deriveBeginnerBlockerContinuation(blocker), null);
  }
  assert.deepEqual(
    appendBoundedComposerInstruction("existing", "new note", ["另一种语言"], 32),
    { status: "appended", value: "existing\nnew note" }
  );
  assert.deepEqual(
    appendBoundedComposerInstruction("existing 另一种语言", "new note", ["另一种语言"], 32),
    { status: "duplicate", value: "existing 另一种语言" }
  );
  assert.deepEqual(
    appendBoundedComposerInstruction("x".repeat(31), "safe boundary", [], 32),
    { status: "full", value: "x".repeat(31) }
  );
  assert.deepEqual(
    appendBoundedComposerInstruction("x".repeat(32), "safe boundary", [], 32),
    { status: "full", value: "x".repeat(32) }
  );
  for (const count of [0, -1, 1.5, Number.NaN, "1", null, undefined]) {
    assert.equal(deriveBeginnerBlockerMaterialMode(count), "collect");
  }
  for (const count of [1, 8]) {
    assert.equal(
      deriveBeginnerBlockerMaterialMode(count),
      "selected_unverified"
    );
  }

  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const noticeSource = readSource("components/InvestigationDetailsTargetNotice.tsx");
  const policySource = readSource("components/beginnerBlockerContinuation.ts");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");
  const currentBlockerFence = consoleSource.match(
    /const currentMaterialBlocker = \([\s\S]*?\n  };/
  )?.[0] ?? "";
  const addHandler = consoleSource.match(
    /const addCurrentBlockerMaterials = \([\s\S]*?\n  };/
  )?.[0] ?? "";
  const deferHandler = consoleSource.match(
    /const deferCurrentBlockerMaterials = \([\s\S]*?\n  };/
  )?.[0] ?? "";
  const focusHandler = consoleSource.match(
    /const focusCurrentBlockerComposer = \([\s\S]*?\n  };/
  )?.[0] ?? "";

  assert.match(policySource, /blocker\?\.type !== "task_blocker"/);
  assert.match(policySource, /blocker\.severity !== "waiting_customer"/);
  assert.doesNotMatch(policySource, /title.*match|message.*match|RegExp/);
  assert.match(noticeSource, /deriveBeginnerBlockerContinuation\(blocker\)/);
  assert.match(noticeSource, /const blockerTitle = continuation[\s\S]*?continuation\.title/);
  assert.match(noticeSource, /const blockerMessage = continuation[\s\S]*?continuation\.message/);
  assert.match(noticeSource, /console\.detailsTarget\.blockerAddMaterials/);
  assert.match(noticeSource, /console\.detailsTarget\.blockerDeferMaterials/);
  assert.match(noticeSource, /deriveBeginnerBlockerMaterialMode\(/);
  assert.match(noticeSource, /materialMode === "selected_unverified"/);
  assert.match(noticeSource, /data-material-state="selected-unverified"/);
  assert.match(noticeSource, /console\.detailsTarget\.blockerMaterialsReady/);
  assert.match(noticeSource, /console\.nextStep\.action\.focusComposer/);
  assert.doesNotMatch(noticeSource, /fetch\(|submit\(|sendAgentChat|transitionTask/);
  assert.match(currentBlockerFence, /activeCaseRef\.current !== targetCaseId/);
  assert.match(currentBlockerFence, /mission\?\.case_id !== targetCaseId/);
  assert.match(currentBlockerFence, /blockerContinuationReadGeneration === null/);
  assert.match(
    currentBlockerFence,
    /missionReadGeneration\.current !== blockerContinuationReadGeneration/
  );
  assert.match(currentBlockerFence, /missionLoading/);
  assert.match(currentBlockerFence, /Boolean\(missionError\)/);
  assert.match(currentBlockerFence, /nextStepRefreshing/);
  assert.match(currentBlockerFence, /candidate\.task_id === taskId/);
  assert.match(addHandler, /currentMaterialBlocker\(taskId\)/);
  assert.match(
    addHandler,
    /prepareBlockerComposerInstruction\([\s\S]*?"console\.detailsTarget\.blockerAddDraft"/
  );
  assert.match(addHandler, /instructionStatus === "full"/);
  assert.match(addHandler, /console\.detailsTarget\.blockerDraftFull/);
  assert.match(addHandler, /setTaskDrawerOpen\(false\)[\s\S]*attachmentInputRef\.current\?\.click\(\)/);
  assert.match(
    deferHandler,
    /prepareBlockerComposerInstruction\([\s\S]*?"console\.detailsTarget\.blockerDeferDraft"/
  );
  assert.match(focusHandler, /currentMaterialBlocker\(taskId\)/);
  assert.match(focusHandler, /turnMaterials\.length === 0/);
  assert.match(
    focusHandler,
    /console\.detailsTarget\.blockerMaterialsReadyPrepared/
  );
  assert.match(focusHandler, /setTaskDrawerOpen\(false\)/);
  assert.doesNotMatch(focusHandler, /setInput|submit\(|sendAgentChat|fetch\(/);
  assert.match(
    deferHandler,
    /focusComposerAfterDrawerCloseRef\.current\s*=[\s\S]*?instructionStatus === "full"[\s\S]*?console\.detailsTarget\.blockerDraftFull[\s\S]*?console\.detailsTarget\.blockerDeferPrepared/
  );
  assert.match(
    consoleSource,
    /if \(!open\) \{[\s\S]{0,260}?focusComposerAfterDrawerCloseRef\.current[\s\S]{0,220}?focusComposer\(noticeKey\)/
  );
  assert.doesNotMatch(
    `${currentBlockerFence}\n${addHandler}\n${deferHandler}\n${focusHandler}`,
    /submit\(|sendAgentChat|transitionTask|requestPack|linkBlockerRecovery/
  );
  assert.match(catalog, /"console\.detailsTarget\.blockerAddMaterials": "补充此项材料"/);
  assert.match(catalog, /"console\.detailsTarget\.blockerAddMaterials": "Add this material"/);
  assert.match(catalog, /不会自动发送或解除当前 blocker/);
  assert.match(catalog, /仍需由你明确发送给 AI 重新核验/);
  assert.match(catalog, /do not send anything or clear the current blocker/);
  assert.match(catalog, /still need to explicitly send it to AI for verification/);
  assert.match(catalog, /输入框已满，说明尚未加入/);
  assert.match(catalog, /The composer is full, so the note was not added/);
  assert.match(catalog, /材料已加入本次消息，但尚未核验/);
  assert.match(catalog, /Material is in this message but has not been verified/);
  assert.match(catalog, /材料尚未发送，当前 blocker 仍未解除/);
  assert.match(catalog, /The material has not been sent, and the current blocker remains unresolved/);
  assert.match(
    consoleSource,
    /selectedTurnMaterialCount=\{turnMaterials\.length\}[\s\S]{0,240}?onFocusBlockerComposer=\{focusCurrentBlockerComposer\}/
  );
  assert.match(
    consoleSource,
    /blockerContinuationReadGeneration !== null[\s\S]{0,160}?mission\?\.case_id === caseId[\s\S]{0,120}?mission\.blockers/
  );
  assert.match(styles, /\.console-current-blocker-actions\s*\{/);
  assert.match(styles, /\.console-current-blocker-material-ready\s*\{/);
  assert.match(
    styles,
    /@media \(max-width: 760px\)[\s\S]*?\.console-current-blocker-actions[\s\S]*?grid-template-columns:/
  );
});

test("investigation next-step strip stays single-action, bilingual, and side-effect free", () => {
  const consoleSource = readPageSource("AIInvestigationConsole.tsx");
  const stripSource = readSource("components/InvestigationNextStepStrip.tsx");
  const policySource = readSource("components/investigationNextStep.ts");
  const actionPolicySource = readSource("components/actionPolicyPresentation.ts");
  const recoverySource = readSource("components/recoveryPresentation.ts");
  const safeReadNoticeSource = readSource("components/SafeReadErrorNotice.tsx");
  const detailsTargetSource = readSource("components/InvestigationDetailsTargetNotice.tsx");
  const caseFencingSource = readSource("security/caseFencing.ts");
  const catalog = readSource("i18n/catalog.ts");
  const styles = readSource("styles.css");
  const toolbarIndex = consoleSource.indexOf('className="console-chat-header console-chat-toolbar"');
  const stripIndex = consoleSource.indexOf("<InvestigationNextStepStrip");
  const composerIndex = consoleSource.indexOf("ref={composerPanelRef}");
  const actionHandler = consoleSource.match(
    /const handleNextStepAction = \(action: InvestigationNextStepAction\) => \{[\s\S]*?  \};/
  )?.[0] ?? "";
  const submitHandler = consoleSource.match(
    /const submit = async \(messageOverride\?: string\) => \{[\s\S]*?\n  \};/
  )?.[0] ?? "";
  const nextStepRefresh = consoleSource.match(
    /const refreshNextStepProjections = async \(\) => \{[\s\S]*?\n  \};/
  )?.[0] ?? "";
  const findingsRefresh = consoleSource.match(
    /const refreshFindings = async \([\s\S]*?\n  \};/
  )?.[0] ?? "";

  assert.ok(toolbarIndex >= 0 && toolbarIndex < stripIndex && stripIndex < composerIndex);
  assert.equal((stripSource.match(/<Button/g) ?? []).length, 1);
  assert.doesNotMatch(consoleSource, /LazyInvestigationNextStepStrip/);
  assert.match(consoleSource, /model=\{nextStepModel\}/);
  assert.match(
    consoleSource,
    /const latestEvidenceResult = deriveBeginnerEvidenceResult\([\s\S]*?turnCaseId:\s*latestTurn\?\.case_id[\s\S]*?runId:\s*latestTurn\?\.runtime_context\?\.run_id/
  );
  assert.match(
    consoleSource,
    /hasSameRunAdvisoryFinding:[\s\S]{0,180}?latestEvidenceResult\.advisory\.length[\s\S]{0,120}?latestEvidenceResult\.advisoryOverflow/
  );
  assert.match(consoleSource, /selectedTurnMaterialCount:\s*turnMaterials\.length/);
  assert.match(
    consoleSource,
    /findingsLoading:\s*sameRunFindingAuthorityRequired && findingsLoading/
  );
  assert.match(
    consoleSource,
    /findingsError:\s*sameRunFindingAuthorityRequired && Boolean\(findingsError\)/
  );
  assert.match(
    consoleSource,
    /const sameRunFindingAuthorityRequired = Boolean\([\s\S]{0,180}?latestTurn\?\.case_id === caseId[\s\S]{0,100}?latestTurn\.runtime_context\?\.run_id/
  );
  assert.match(consoleSource, /assertRunHistoryIdentity\([\s\S]*?listAgentRuns/);
  assert.match(consoleSource, /trustedHistory\.runs\.forEach\([\s\S]*?assertRunStatusIdentity/);
  assert.match(consoleSource, /trustedStatus\.result[\s\S]*?assertCaseIdentity\(trustedStatus\.result/);
  assert.match(consoleSource, /statusPayload\.case_id !== accepted\.case_id/);
  assert.match(consoleSource, /listAgentConfirmations\([\s\S]*?assertCaseIdentity/);
  assert.match(consoleSource, /listActionApprovals\([\s\S]*?assertCaseIdentity/);
  assert.match(consoleSource, /response\.attachments\.forEach/);
  assert.match(actionHandler, /activeCaseRef\.current !== targetCaseId/);
  assert.match(actionHandler, /focusComposer\("console\.nextStep\.composerFocused"\)/);
  assert.doesNotMatch(actionHandler, /submit\(/);
  assert.doesNotMatch(actionHandler, /sendAgentChat|resolveActionApproval|resolveAgentConfirmation/);
  assert.match(
    submitHandler,
    /requestGeneration\.current !== generation[\s\S]*?runGeneration\.current !== runToken[\s\S]*?activeCaseRef\.current !== caseId/
  );
  assert.match(
    submitHandler,
    /requestGeneration\.current === generation[\s\S]*?runGeneration\.current === runToken[\s\S]*?activeCaseRef\.current === caseId[\s\S]*?setError/
  );
  assert.match(consoleSource, /const missionReadGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const historyReadGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const attachmentReadGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const confirmationReadGeneration = useRef\(0\)/);
  assert.match(consoleSource, /const actionApprovalReadGeneration = useRef\(0\)/);
  assert.match(caseFencingSource, /export function isCurrentReadFence/);
  assert.match(
    consoleSource,
    /missionReadGeneration\.current !== readGeneration[\s\S]*?return null/
  );
  assert.match(
    nextStepRefresh,
    /const missionFence = readFence\([\s\S]*?missionReadGeneration\.current[\s\S]*?results\[0\]\.status === "rejected" &&[\s\S]*?isCurrentReadFence\([\s\S]*?missionFence[\s\S]*?setMissionError/
  );
  assert.match(
    nextStepRefresh,
    /const historyFence = readFence\([\s\S]*?historyReadGeneration\.current[\s\S]*?results\[1\]\.status === "rejected" &&[\s\S]*?isCurrentReadFence\([\s\S]*?historyFence[\s\S]*?setHistoryError/
  );
  assert.match(
    nextStepRefresh,
    /const attachmentFence = readFence\([\s\S]*?attachmentReadGeneration\.current[\s\S]*?results\[2\]\.status === "rejected" &&[\s\S]*?isCurrentReadFence\([\s\S]*?attachmentFence[\s\S]*?setAttachmentError/
  );
  assert.match(
    nextStepRefresh,
    /const findingsRequest = refreshFindings\(generation, targetCaseId\)[\s\S]*?Promise\.allSettled\([\s\S]*?findingsRequest/
  );
  assert.match(
    findingsRefresh,
    /const fence = readFence\(targetCaseId, generation, readGeneration\)[\s\S]*?isCurrentReadFence\([\s\S]*?findingsReadGeneration\.current[\s\S]*?catch \(currentError\)[\s\S]*?if \(isCurrentFindingsRead\(\)\)[\s\S]*?setFindingsError/
  );
  assert.doesNotMatch(
    consoleSource,
    /\.finally\(\(\) => setAttachmentLoading\(false\)\)/
  );
  assert.match(
    consoleSource,
    /attachmentReadGeneration\.current === readGeneration[\s\S]{0,320}?activeCaseRef\.current === targetCaseId[\s\S]{0,160}?setAttachmentLoading\(false\)/
  );
  assert.match(consoleSource, /confirmationReadGeneration\.current \+= 1/);
  assert.match(consoleSource, /actionApprovalReadGeneration\.current \+= 1/);
  assert.match(
    consoleSource,
    /confirmationReadGeneration\.current \+= 1;[\s\S]{0,420}?setConfirmationLoading\(false\)[\s\S]{0,220}?setConfirmations/
  );
  assert.match(
    consoleSource,
    /actionApprovalReadGeneration\.current \+= 1;[\s\S]{0,420}?setActionApprovalLoading\(false\)[\s\S]{0,220}?setActionApprovals/
  );
  assert.doesNotMatch(policySource, /system\/readiness|submit\(|sendAgentChat|MiniMax/);
  assert.doesNotMatch(policySource, /assistant_message|next_suggestions|tool_calls/);
  assert.match(
    policySource,
    /selectedTurnMaterialCount > 0 && hasSameRunAdvisoryFinding[\s\S]*?"continue_with_materials"/
  );
  assert.match(
    policySource,
    /if \(hasStagedMaterial\)[\s\S]*?"select_case_material"/
  );
  assert.match(
    policySource,
    /if \(hasSameRunAdvisoryFinding\)[\s\S]*?"verify_pending_findings"/
  );
  assert.match(
    consoleSource,
    /const nextStepOwnsMaterialAction =[\s\S]{0,260}?action\.kind === "open_details"[\s\S]{0,120}?action\.target === "materials"/
  );
  assert.match(stripSource, /role="status"/);
  assert.match(stripSource, /aria-live="polite"/);
  assert.match(stripSource, /aria-atomic="true"/);
  assert.ok(stripSource.indexOf('role="status"') < stripSource.indexOf("<Button"));
  assert.doesNotMatch(stripSource.match(/<section[\s\S]*?>/)?.[0] ?? "", /aria-live/);
  assert.match(stripSource, /statusRef\.current\?\.focus\(\{ preventScroll: true \}\)/);
  assert.match(consoleSource, /runStreamRef\.current\?\.focus\(\{ preventScroll: true \}\)/);
  assert.match(consoleSource, /prefers-reduced-motion: reduce/);
  assert.match(consoleSource, /className="console-run-stream"[\s\S]*?tabIndex=\{-1\}/);
  assert.match(catalog, /"console\.nextStep\.title": "下一步"/);
  assert.match(catalog, /"console\.nextStep\.title": "Next step"/);
  assert.match(catalog, /"console\.nextStep\.state\.verifyPendingFindings"/);
  assert.match(catalog, /"console\.nextStep\.state\.continueWithMaterials"/);
  assert.match(catalog, /显式发送后 AI 才会重新核验/);
  assert.match(catalog, /AI will re-check only after you explicitly send it/);
  assert.match(consoleSource, /useState<I18nKey \| null>\(null\)/);
  assert.match(consoleSource, /composerPlacementNoticeKey \? t\(composerPlacementNoticeKey\) : ""/);
  assert.match(consoleSource, /deriveActionPolicyPresentation/);
  assert.match(consoleSource, /actionPolicyPresentation\.labelKey/);
  assert.match(consoleSource, /actionPolicyPresentation\.descriptionKey/);
  assert.match(actionPolicySource, /profile === "prototype_full_access"/);
  assert.match(catalog, /"console\.policy\.directSystemActions": "AI 可直接执行系统操作"/);
  assert.match(catalog, /"console\.policy\.directSystemActions": "AI can perform system actions directly"/);
  assert.match(consoleSource, /console\.policy\.technicalDetails/);
  assert.match(
    policySource,
    /\| "blocker"[\s\S]{0,80}?\| "materials"[\s\S]{0,80}?\| "delivery"/
  );
  assert.match(stripSource, /console\.nextStep\.action\.openBlocker/);
  assert.match(stripSource, /console\.nextStep\.action\.openMaterials/);
  assert.match(consoleSource, /openTaskDrawer\(action\.target\)/);
  assert.match(
    consoleSource,
    /target === "overview"[\s\S]{0,120}?target === "decision"[\s\S]{0,120}?target === "materials"[\s\S]{0,120}?target === "delivery"/
  );
  assert.match(consoleSource, /target\?\.focus\(\{ preventScroll: true \}\)/);
  assert.match(
    consoleSource,
    /detailsTarget === "materials"[\s\S]{0,100}?detailsMaterialsRef\.current/
  );
  assert.match(consoleSource, /ref=\{detailsMaterialsRef\}/);
  assert.match(
    consoleSource,
    /ref=\{detailsMaterialsRef\}[\s\S]{0,160}?role="region"[\s\S]{0,120}?aria-label=\{t\("console\.attachment\.title"\)\}/
  );
  assert.match(detailsTargetSource, /blockers\[0\]/);
  assert.match(detailsTargetSource, /console\.detailsTarget\.blockerBoundary/);
  assert.match(safeReadNoticeSource, /safeReadDiagnostic\(rawError\)/);
  assert.match(recoverySource, /read_failed_http_/);
  assert.doesNotMatch(safeReadNoticeSource, /\{rawError\}/);
  assert.doesNotMatch(catalog, /Refresh the reads|Case-authority review/);
  assert.match(styles, /\.console-next-step-strip\s*\{[\s\S]*?grid-template-columns:/);
  assert.match(
    styles,
    /\.investigation-console \.console-chat-actions \.console-policy-tag\s*\{[\s\S]*?white-space:\s*normal;[\s\S]*?overflow-wrap:\s*anywhere;/
  );
  assert.match(
    styles,
    /\.investigation-console \.console-workbench-grid\s*\{\s*order:\s*4;/
  );
  assert.match(
    styles,
    /\.investigation-console \.console-composer\s*\{\s*order:\s*3;/
  );
  assert.match(
    styles,
    /\.investigation-console \.console-next-step-strip\s*\{\s*order:\s*2;/
  );
  assert.doesNotMatch(styles, /data-tone="success"/);
  assert.match(
    styles,
    /@media \(max-width: 760px\)[\s\S]*?\.console-next-step-action\s*\{[\s\S]*?width:\s*100%/
  );
});
