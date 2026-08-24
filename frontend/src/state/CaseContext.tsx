import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode
} from "react";
import {
  getCaseBootstrap,
  getSettings,
  type CaseBootstrapResponse,
  type RuntimeAvailableCase
} from "../api/client";
import {
  createPendingInvestigationObjective,
  type PendingInvestigationObjective
} from "./pendingInvestigationObjective";

export const DEFAULT_CASE_ID = "CASE-20260624-demo";

interface CaseContextValue {
  caseId: string;
  hasActiveCase: boolean;
  setCaseId: (caseId: string) => void;
  latestProgressNote: { caseId: string; markdown: string } | null;
  setLatestProgressNote: (markdown: string) => void;
  caseContextLoading: boolean;
  caseContextError: string | null;
  availableCases: RuntimeAvailableCase[];
  refreshRuntimeSettings: () => Promise<void>;
  caseBootstrap: CaseBootstrapResponse | null;
  caseBootstrapLoading: boolean;
  caseBootstrapError: string | null;
  refreshCaseBootstrap: () => Promise<void>;
  pendingInvestigationObjective: PendingInvestigationObjective | null;
  setPendingInvestigationObjective: (
    caseId: string,
    objective: string
  ) => boolean;
  clearPendingInvestigationObjective: (caseId: string) => void;
}

const CaseContext = createContext<CaseContextValue | null>(null);

export function CaseProvider({ children }: { children: ReactNode }) {
  const [caseId, setCaseIdState] = useState("");
  const [latestProgressNote, setLatestProgressNoteState] = useState<{
    caseId: string;
    markdown: string;
  } | null>(null);
  const [caseContextLoading, setCaseContextLoading] = useState(true);
  const [caseContextError, setCaseContextError] = useState<string | null>(null);
  const [availableCases, setAvailableCases] = useState<RuntimeAvailableCase[]>([]);
  const [caseBootstrap, setCaseBootstrap] = useState<CaseBootstrapResponse | null>(
    null
  );
  const [caseBootstrapLoading, setCaseBootstrapLoading] = useState(true);
  const [caseBootstrapError, setCaseBootstrapError] = useState<string | null>(null);
  const [pendingInvestigationObjective, setPendingInvestigationObjectiveState] =
    useState<PendingInvestigationObjective | null>(null);
  const caseProviderMountedRef = useRef(false);
  const caseIdRef = useRef("");
  const runtimeSettingsRequestRef = useRef(0);
  const caseBootstrapRequestRef = useRef(0);
  const localCaseVersionRef = useRef(0);

  const setCaseId = useCallback((nextCaseId: string) => {
    const normalizedCaseId = nextCaseId.trim();
    if (normalizedCaseId === caseIdRef.current) {
      return;
    }
    caseIdRef.current = normalizedCaseId;
    localCaseVersionRef.current += 1;
    caseBootstrapRequestRef.current += 1;
    setCaseBootstrap(null);
    setCaseBootstrapError(null);
    setCaseBootstrapLoading(normalizedCaseId.length > 0);
    setLatestProgressNoteState(null);
    setPendingInvestigationObjectiveState(null);
    setCaseIdState(normalizedCaseId);
  }, []);

  const setLatestProgressNote = useCallback((markdown: string) => {
    const targetCaseId = caseIdRef.current.trim();
    if (!targetCaseId) {
      setLatestProgressNoteState(null);
      return;
    }
    setLatestProgressNoteState({
      caseId: targetCaseId,
      markdown
    });
  }, []);

  const setPendingInvestigationObjective = useCallback(
    (targetCaseId: string, objective: string) => {
      const pending = createPendingInvestigationObjective(
        caseIdRef.current,
        targetCaseId,
        objective
      );
      if (!pending) {
        return false;
      }
      setPendingInvestigationObjectiveState(pending);
      return true;
    },
    []
  );

  const clearPendingInvestigationObjective = useCallback(
    (targetCaseId: string) => {
      const normalizedTargetCaseId = targetCaseId.trim();
      setPendingInvestigationObjectiveState((current) =>
        current?.caseId === normalizedTargetCaseId ? null : current
      );
    },
    []
  );

  const refreshRuntimeSettings = useCallback(async () => {
    const requestId = ++runtimeSettingsRequestRef.current;
    const localCaseVersion = localCaseVersionRef.current;
    if (!caseProviderMountedRef.current) {
      return;
    }

    setCaseContextLoading(true);
    setCaseContextError(null);
    try {
      const payload = await getSettings();
      if (!caseProviderMountedRef.current || requestId !== runtimeSettingsRequestRef.current) {
        return;
      }
      setAvailableCases(payload.available_cases ?? []);
      if (localCaseVersion === localCaseVersionRef.current) {
        const nextCaseId = payload.active_case_id ?? "";
        if (nextCaseId !== caseIdRef.current) {
          caseIdRef.current = nextCaseId;
          caseBootstrapRequestRef.current += 1;
          setCaseBootstrap(null);
          setCaseBootstrapError(null);
          setCaseBootstrapLoading(nextCaseId.length > 0);
          setLatestProgressNoteState(null);
          setPendingInvestigationObjectiveState(null);
          setCaseIdState(nextCaseId);
        }
      }
    } catch (currentError) {
      if (!caseProviderMountedRef.current || requestId !== runtimeSettingsRequestRef.current) {
        return;
      }
      setCaseContextError(
        currentError instanceof Error
          ? currentError.message
          : "settings request failed"
      );
    } finally {
      if (!caseProviderMountedRef.current || requestId !== runtimeSettingsRequestRef.current) {
        return;
      }
      setCaseContextLoading(false);
    }
  }, []);

  const refreshCaseBootstrap = useCallback(async () => {
    const targetCaseId = caseIdRef.current.trim();
    const requestId = ++caseBootstrapRequestRef.current;
    if (!caseProviderMountedRef.current) {
      return;
    }
    if (!targetCaseId) {
      setCaseBootstrap(null);
      setCaseBootstrapError(null);
      setCaseBootstrapLoading(false);
      return;
    }

    setCaseBootstrapLoading(true);
    setCaseBootstrapError(null);
    try {
      const payload = await getCaseBootstrap(targetCaseId);
      if (
        !caseProviderMountedRef.current ||
        requestId !== caseBootstrapRequestRef.current ||
        targetCaseId !== caseIdRef.current
      ) {
        return;
      }
      if (payload.case_id !== targetCaseId) {
        throw new Error("Case bootstrap response does not match the Active Case.");
      }
      setCaseBootstrap(payload);
    } catch (currentError) {
      if (
        !caseProviderMountedRef.current ||
        requestId !== caseBootstrapRequestRef.current ||
        targetCaseId !== caseIdRef.current
      ) {
        return;
      }
      setCaseBootstrap(null);
      setCaseBootstrapError(
        currentError instanceof Error
          ? currentError.message
          : "case bootstrap request failed"
      );
    } finally {
      if (
        !caseProviderMountedRef.current ||
        requestId !== caseBootstrapRequestRef.current ||
        targetCaseId !== caseIdRef.current
      ) {
        return;
      }
      setCaseBootstrapLoading(false);
    }
  }, []);

  useEffect(() => {
    caseProviderMountedRef.current = true;
    void refreshRuntimeSettings();
    return () => {
      caseProviderMountedRef.current = false;
      runtimeSettingsRequestRef.current += 1;
      caseBootstrapRequestRef.current += 1;
    };
  }, [refreshRuntimeSettings]);

  useEffect(() => {
    if (!caseProviderMountedRef.current) {
      return;
    }
    void refreshCaseBootstrap();
  }, [caseId, refreshCaseBootstrap]);

  const value = useMemo<CaseContextValue>(
    () => ({
      caseId,
      hasActiveCase: caseId.length > 0,
      setCaseId,
      latestProgressNote,
      setLatestProgressNote,
      caseContextLoading,
      caseContextError,
      availableCases,
      refreshRuntimeSettings,
      caseBootstrap,
      caseBootstrapLoading,
      caseBootstrapError,
      refreshCaseBootstrap,
      pendingInvestigationObjective,
      setPendingInvestigationObjective,
      clearPendingInvestigationObjective
    }),
    [
      availableCases,
      caseBootstrap,
      caseBootstrapError,
      caseBootstrapLoading,
      caseContextError,
      caseContextLoading,
      caseId,
      clearPendingInvestigationObjective,
      latestProgressNote,
      pendingInvestigationObjective,
      refreshCaseBootstrap,
      refreshRuntimeSettings,
      setCaseId,
      setLatestProgressNote,
      setPendingInvestigationObjective
    ]
  );

  return <CaseContext.Provider value={value}>{children}</CaseContext.Provider>;
}

export function useCaseContext(): CaseContextValue {
  const context = useContext(CaseContext);
  if (context === null) {
    throw new Error("useCaseContext must be used inside CaseProvider.");
  }
  return context;
}
