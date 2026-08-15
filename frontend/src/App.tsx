import { useEffect } from "react";
import AppLayout from "./components/AppLayout";
import AIInvestigationConsole from "./pages/AIInvestigationConsole";
import AiProgress from "./pages/AiProgress";
import AiRecommendations from "./pages/AiRecommendations";
import CaseGraph from "./pages/CaseGraph";
import CommandCenter from "./pages/CommandCenter";
import Dashboard from "./pages/Dashboard";
import EvidenceSearch from "./pages/EvidenceSearch";
import InvestigationNotebook from "./pages/InvestigationNotebook";
import LogImport from "./pages/LogImport";
import NatTrace from "./pages/NatTrace";
import ScenarioImport from "./pages/ScenarioImport";
import Settings from "./pages/Settings";
import FirstRunExperience from "./components/FirstRunExperience";
import { CaseProvider, useCaseContext } from "./state/CaseContext";
import {
  useWorkspaceNavigation,
  WorkspaceProvider,
  isWorkspaceAvailable,
  type WorkspaceId
} from "./state/WorkspaceContext";

function ActiveWorkspace({ workspace, caseId }: { workspace: WorkspaceId; caseId: string }) {
  switch (workspace) {
    case "ai-investigation-console":
      return <AIInvestigationConsole key={caseId} />;
    case "dashboard":
      return <Dashboard />;
    case "investigation-notebook":
      return <InvestigationNotebook />;
    case "scenario-import":
      return <ScenarioImport />;
    case "log-import":
      return <LogImport />;
    case "evidence-search":
      return <EvidenceSearch />;
    case "case-graph":
      return <CaseGraph />;
    case "nat-trace":
      return <NatTrace />;
    case "command-center":
      return <CommandCenter />;
    case "ai-recommendations":
      return <AiRecommendations />;
    case "ai-progress":
      return <AiProgress />;
    case "settings":
      return <Settings />;
  }
}

function AppWorkspaceContent() {
  const {
    caseId,
    caseContextLoading,
    hasActiveCase,
    caseBootstrap,
    caseBootstrapLoading
  } = useCaseContext();
  const { activeWorkspace, openWorkspace } = useWorkspaceNavigation();
  const bootstrapCompleted =
    hasActiveCase &&
    caseBootstrap?.case_id === caseId &&
    caseBootstrap.completed &&
    caseBootstrap.status === "completed";
  const workspaceLoading =
    caseContextLoading || (hasActiveCase && caseBootstrapLoading);

  useEffect(() => {
    if (
      !isWorkspaceAvailable(activeWorkspace, {
        hasActiveCase,
        bootstrapCompleted
      })
    ) {
      openWorkspace("ai-investigation-console");
    }
  }, [activeWorkspace, hasActiveCase, bootstrapCompleted, openWorkspace]);

  return (
    <AppLayout>
      {workspaceLoading ? (
        <FirstRunExperience loading />
      ) : bootstrapCompleted ? (
        <ActiveWorkspace workspace={activeWorkspace} caseId={caseId} />
      ) : (
        activeWorkspace === "scenario-import" ? (
          <ScenarioImport />
        ) : activeWorkspace === "log-import" && hasActiveCase ? (
          <LogImport />
        ) : activeWorkspace === "settings" ? (
          <Settings />
        ) : (
          <FirstRunExperience />
        )
      )}
    </AppLayout>
  );
}

function AppWorkspace() {
  return (
    <WorkspaceProvider>
      <AppWorkspaceContent />
    </WorkspaceProvider>
  );
}

function App() {
  return (
    <CaseProvider>
      <AppWorkspace />
    </CaseProvider>
  );
}

export default App;
