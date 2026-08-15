import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

export const WORKSPACE_IDS = [
  "ai-investigation-console",
  "dashboard",
  "investigation-notebook",
  "scenario-import",
  "log-import",
  "evidence-search",
  "case-graph",
  "nat-trace",
  "command-center",
  "ai-recommendations",
  "ai-progress",
  "settings"
] as const;

export type WorkspaceId = (typeof WORKSPACE_IDS)[number];

export interface WorkspaceAvailability {
  hasActiveCase: boolean;
  bootstrapCompleted: boolean;
}

export function getAvailableWorkspaceIds({
  hasActiveCase,
  bootstrapCompleted
}: WorkspaceAvailability): WorkspaceId[] {
  if (!hasActiveCase) {
    return ["ai-investigation-console", "scenario-import", "settings"];
  }
  if (!bootstrapCompleted) {
    return [
      "ai-investigation-console",
      "scenario-import",
      "log-import",
      "settings"
    ];
  }
  return [...WORKSPACE_IDS];
}

export function isWorkspaceAvailable(
  workspace: WorkspaceId,
  availability: WorkspaceAvailability
): boolean {
  return getAvailableWorkspaceIds(availability).includes(workspace);
}

export function isWorkspaceId(value: string): value is WorkspaceId {
  return (WORKSPACE_IDS as readonly string[]).includes(value);
}

interface WorkspaceContextValue {
  activeWorkspace: WorkspaceId;
  openWorkspace: (workspace: WorkspaceId) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>(
    "ai-investigation-console"
  );
  const value = useMemo(
    () => ({
      activeWorkspace,
      openWorkspace: (workspace: WorkspaceId) => setActiveWorkspace(workspace)
    }),
    [activeWorkspace]
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspaceNavigation(): WorkspaceContextValue {
  const context = useContext(WorkspaceContext);
  if (!context) {
    throw new Error("useWorkspaceNavigation must be used inside WorkspaceProvider");
  }
  return context;
}
