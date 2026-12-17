import { useCallback, useEffect, useRef, useState } from "react";
import type {
  HealthResponse,
  PresetProfileView,
  ProviderPresetId,
  ProviderPresetInfo,
  ProviderSettings,
  ProviderSettingsView,
  TraceRunDetail,
  TraceRunSummary,
  WSEvent,
} from "../types/api";
import {
  createRun,
  deleteRun,
  getHealth,
  getRunDetail,
  getSettings,
  listRuns,
  loadDemoTraces,
  runDiagnosis,
  updateSettings,
} from "../lib/apiClient";
import { errorMessage } from "../lib/format";
import { isRecord } from "../lib/guards";
import {
  computeCallTotals,
  extractDiagnosisReport,
  mergeCalls,
} from "../lib/traceHelpers";

const DEMO_RUN_ID = "demo-bloat-tax";

export interface TraceWorkspaceController {
  health: HealthResponse | null;
  settings: ProviderSettingsView | null;
  presets: ProviderPresetInfo[];
  presetProfiles: Partial<Record<ProviderPresetId, PresetProfileView>>;
  runs: TraceRunSummary[];
  runsLoaded: boolean;
  selectedRunId: string | null;
  runDetail: TraceRunDetail | null;
  runLoading: boolean;
  runError: string | null;
  bootstrapError: string | null;
  loadingDemo: boolean;
  creatingRun: boolean;
  deletingRun: boolean;
  diagnosing: boolean;
  diagnosisError: string | null;
  settingsSaving: boolean;
  settingsError: string | null;
  bootstrap: () => Promise<void>;
  refreshRuns: () => Promise<void>;
  selectRun: (runId: string | null) => void;
  reloadDetail: () => void;
  loadDemo: () => Promise<string | null>;
  createNewRun: () => Promise<string | null>;
  deleteSelectedRun: () => Promise<string | null>;
  saveSettings: (payload: ProviderSettings) => Promise<boolean>;
  clearSettingsError: () => void;
  startDiagnosis: (exportPatch: boolean) => Promise<string | null>;
  applyEvent: (event: WSEvent) => void;
}

function preferredRunId(runs: TraceRunSummary[]): string | null {
  if (runs.length === 0) {
    return null;
  }
  const demo = runs.find((run) => run.run_id === DEMO_RUN_ID);
  return (demo ?? runs[0]).run_id;
}

function extractLoadDemoRunId(result: unknown): string | null {
  if (Array.isArray(result)) {
    for (const item of result) {
      const nested = extractLoadDemoRunId(item);
      if (nested !== null) {
        return nested;
      }
    }
    return null;
  }
  if (isRecord(result)) {
    const direct = result["run_id"] ?? result["demo_run_id"] ?? result["id"];
    if (typeof direct === "string" && direct.length > 0) {
      return direct;
    }
    const nestedRuns = result["runs"];
    if (Array.isArray(nestedRuns)) {
      return extractLoadDemoRunId(nestedRuns);
    }
  }
  return null;
}

function formatRunTitle(): string {
  const clock = new Date().toLocaleTimeString("en-US", { hour12: false });
  return `New Run · ${clock}`;
}

export function useTraceWorkspace(): TraceWorkspaceController {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [settings, setSettings] = useState<ProviderSettingsView | null>(null);
  const [presets, setPresets] = useState<ProviderPresetInfo[]>([]);
  const [presetProfiles, setPresetProfiles] = useState<
    Partial<Record<ProviderPresetId, PresetProfileView>>
  >({});
  const [runs, setRuns] = useState<TraceRunSummary[]>([]);
  const [runsLoaded, setRunsLoaded] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<TraceRunDetail | null>(null);
  const [runLoading, setRunLoading] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [detailReloadTick, setDetailReloadTick] = useState(0);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  const [loadingDemo, setLoadingDemo] = useState(false);
  const [creatingRun, setCreatingRun] = useState(false);
  const [deletingRun, setDeletingRun] = useState(false);
  const [diagnosing, setDiagnosing] = useState(false);
  const [diagnosisError, setDiagnosisError] = useState<string | null>(null);
  const [settingsSaving, setSettingsSaving] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  const runsRef = useRef(runs);
  runsRef.current = runs;
  const selectedRunIdRef = useRef(selectedRunId);
  selectedRunIdRef.current = selectedRunId;
  const runDetailRef = useRef(runDetail);
  runDetailRef.current = runDetail;
  const detailVersionRef = useRef(0);
  const diagnosingRef = useRef(false);
  const diagnosisTokenRef = useRef(0);

  const applyRuns = useCallback(
    (nextRuns: TraceRunSummary[], autoSelect: boolean): void => {
      runsRef.current = nextRuns;
      setRuns(nextRuns);
      setRunsLoaded(true);
      const current = selectedRunIdRef.current;
      let nextSelected = current;
      if (nextRuns.length === 0) {
        nextSelected = null;
      } else if (current === null) {
        nextSelected = autoSelect ? preferredRunId(nextRuns) : null;
      } else if (!nextRuns.some((run) => run.run_id === current)) {
        nextSelected = preferredRunId(nextRuns);
      }
      if (nextSelected !== current) {
        selectedRunIdRef.current = nextSelected;
        setSelectedRunId(nextSelected);
      }
    },
    [],
  );

  const refreshRuns = useCallback(async (): Promise<void> => {
    try {
      const nextRuns = await listRuns();
      applyRuns(nextRuns, false);
    } catch {
      // Background refreshes stay quiet; the bootstrap banner covers outages.
    }
  }, [applyRuns]);

  const bootstrap = useCallback(async (): Promise<void> => {
    const [healthResult, settingsResult, runsResult] = await Promise.allSettled([
      getHealth(),
      getSettings(),
      listRuns(),
    ]);
    const errors: string[] = [];
    if (healthResult.status === "fulfilled") {
      setHealth(healthResult.value);
    } else {
      errors.push(`Health check failed: ${errorMessage(healthResult.reason)}`);
    }
    if (settingsResult.status === "fulfilled") {
      setSettings(settingsResult.value.settings);
      setPresets(settingsResult.value.presets);
      setPresetProfiles(settingsResult.value.preset_profiles ?? {});
    } else {
      errors.push(`Failed to load settings: ${errorMessage(settingsResult.reason)}`);
    }
    if (runsResult.status === "fulfilled") {
      applyRuns(runsResult.value, true);
    } else {
      errors.push(`Failed to load runs: ${errorMessage(runsResult.reason)}`);
      setRunsLoaded(true);
    }
    setBootstrapError(errors.length > 0 ? errors.join("; ") : null);
  }, [applyRuns]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    diagnosisTokenRef.current += 1;
    diagnosingRef.current = false;
    setDiagnosing(false);
    setDiagnosisError(null);
    setRunError(null);
    if (selectedRunId === null) {
      setRunDetail(null);
      setRunLoading(false);
      return;
    }
    let cancelled = false;
    setRunDetail((prev) => (prev !== null && prev.run_id !== selectedRunId ? null : prev));
    setRunLoading(true);
    const versionAtStart = detailVersionRef.current;
    getRunDetail(selectedRunId)
      .then((detail) => {
        if (cancelled || selectedRunIdRef.current !== selectedRunId) {
          return;
        }
        setRunLoading(false);
        if (detailVersionRef.current !== versionAtStart) {
          return;
        }
        detailVersionRef.current += 1;
        setRunDetail(detail);
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        setRunError(errorMessage(error));
        setRunLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRunId, detailReloadTick]);

  const selectRun = useCallback((runId: string | null): void => {
    selectedRunIdRef.current = runId;
    setSelectedRunId(runId);
  }, []);

  const reloadDetail = useCallback((): void => {
    setDetailReloadTick((tick) => tick + 1);
  }, []);

  const loadDemo = useCallback(async (): Promise<string | null> => {
    setLoadingDemo(true);
    try {
      const result = await loadDemoTraces();
      let nextRuns = runsRef.current;
      try {
        nextRuns = await listRuns();
        applyRuns(nextRuns, false);
      } catch {
        void refreshRuns();
      }
      let target = extractLoadDemoRunId(result);
      if (target === null || !nextRuns.some((run) => run.run_id === target)) {
        target = nextRuns.some((run) => run.run_id === DEMO_RUN_ID)
          ? DEMO_RUN_ID
          : (preferredRunId(nextRuns) ?? target ?? DEMO_RUN_ID);
      }
      selectedRunIdRef.current = target;
      setSelectedRunId(target);
      setDetailReloadTick((tick) => tick + 1);
      setBootstrapError(null);
      return null;
    } catch (error) {
      return errorMessage(error);
    } finally {
      setLoadingDemo(false);
    }
  }, [applyRuns, refreshRuns]);

  const createNewRun = useCallback(async (): Promise<string | null> => {
    setCreatingRun(true);
    try {
      const created = await createRun({ title: formatRunTitle(), session_id: null });
      try {
        const nextRuns = await listRuns();
        applyRuns(nextRuns, false);
      } catch {
        void refreshRuns();
      }
      selectedRunIdRef.current = created.run_id;
      setSelectedRunId(created.run_id);
      return null;
    } catch (error) {
      return errorMessage(error);
    } finally {
      setCreatingRun(false);
    }
  }, [applyRuns, refreshRuns]);

  const deleteSelectedRun = useCallback(async (): Promise<string | null> => {
    const runId = selectedRunIdRef.current;
    if (runId === null) {
      return null;
    }
    setDeletingRun(true);
    try {
      await deleteRun(runId);
      try {
        const nextRuns = await listRuns();
        applyRuns(nextRuns, false);
        if (selectedRunIdRef.current === runId) {
          const fallback = preferredRunId(nextRuns.filter((run) => run.run_id !== runId));
          selectedRunIdRef.current = fallback;
          setSelectedRunId(fallback);
        }
      } catch {
        void refreshRuns();
      }
      return null;
    } catch (error) {
      return errorMessage(error);
    } finally {
      setDeletingRun(false);
    }
  }, [applyRuns, refreshRuns]);

  const saveSettings = useCallback(async (payload: ProviderSettings): Promise<boolean> => {
    setSettingsSaving(true);
    setSettingsError(null);
    try {
      const response = await updateSettings(payload);
      setSettings(response.settings);
      setPresets(response.presets);
      setPresetProfiles(response.preset_profiles ?? {});
      void getHealth().then(setHealth).catch(() => undefined);
      return true;
    } catch (error) {
      setSettingsError(errorMessage(error));
      return false;
    } finally {
      setSettingsSaving(false);
    }
  }, []);

  const clearSettingsError = useCallback((): void => {
    setSettingsError(null);
  }, []);

  const startDiagnosis = useCallback(
    async (exportPatch: boolean): Promise<string | null> => {
      const runId = selectedRunIdRef.current;
      if (runId === null) {
        return "Select a trace run first";
      }
      if (diagnosingRef.current) {
        return null;
      }
      diagnosisTokenRef.current += 1;
      const token = diagnosisTokenRef.current;
      diagnosingRef.current = true;
      setDiagnosing(true);
      setDiagnosisError(null);
      if (runDetailRef.current?.run_id === runId) {
        detailVersionRef.current += 1;
        setRunDetail((prev) =>
          prev && prev.run_id === runId ? { ...prev, diagnosis_status: "running" } : prev,
        );
      }
      try {
        const result = await runDiagnosis(runId, exportPatch);
        const report = extractDiagnosisReport(result);
        if (report !== null) {
          if (selectedRunIdRef.current === runId) {
            diagnosisTokenRef.current += 1;
            diagnosingRef.current = false;
            setDiagnosing(false);
            setDiagnosisError(null);
            if (runDetailRef.current?.run_id === runId) {
              detailVersionRef.current += 1;
              setRunDetail((prev) =>
                prev && prev.run_id === runId
                  ? { ...prev, diagnosis_status: "completed", latest_diagnosis: report }
                  : prev,
              );
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
        } else {
          window.setTimeout(() => {
            if (diagnosisTokenRef.current === token && selectedRunIdRef.current === runId) {
              diagnosingRef.current = false;
              setDiagnosing(false);
            }
          }, 260_000);
        }
        void refreshRuns();
        return null;
      } catch (error) {
        if (selectedRunIdRef.current === runId) {
          diagnosisTokenRef.current += 1;
          diagnosingRef.current = false;
          setDiagnosing(false);
          setDiagnosisError(errorMessage(error));
          if (runDetailRef.current?.run_id === runId) {
            detailVersionRef.current += 1;
            setRunDetail((prev) =>
              prev && prev.run_id === runId ? { ...prev, diagnosis_status: "failed" } : prev,
            );
          }
        }
        return errorMessage(error);
      }
    },
    [refreshRuns],
  );

  const applyEvent = useCallback(
    (event: WSEvent): void => {
      const selected = selectedRunIdRef.current;
      switch (event.type) {
        case "proxy.call_started": {
          if (runsRef.current.some((run) => run.run_id === event.run_id)) {
            setRuns((prev) =>
              prev.map((run) =>
                run.run_id === event.run_id
                  ? { ...run, status: "active", updated_at: event.ts }
                  : run,
              ),
            );
          } else {
            void refreshRuns();
          }
          if (event.run_id === selected) {
            if (runDetailRef.current?.run_id === event.run_id) {
              detailVersionRef.current += 1;
              setRunDetail((prev) =>
                prev && prev.run_id === event.run_id
                  ? { ...prev, status: "active", updated_at: event.ts }
                  : prev,
              );
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
          break;
        }
        case "proxy.call_completed": {
          if (event.run_id === selected) {
            if (runDetailRef.current?.run_id === event.run_id) {
              detailVersionRef.current += 1;
              setRunDetail((prev) => {
                if (!prev || prev.run_id !== event.run_id) {
                  return prev;
                }
                const calls = mergeCalls(prev.calls, event.payload);
                const totals = computeCallTotals(calls);
                return { ...prev, calls, ...totals, updated_at: event.ts };
              });
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
          void refreshRuns();
          break;
        }
        case "analyzer.findings_updated": {
          if (event.run_id === selected) {
            if (runDetailRef.current?.run_id === event.run_id) {
              detailVersionRef.current += 1;
              setRunDetail((prev) =>
                prev && prev.run_id === event.run_id
                  ? { ...prev, findings: event.payload.findings }
                  : prev,
              );
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
          void refreshRuns();
          break;
        }
        case "doctor.completed": {
          if (event.run_id === selected) {
            diagnosisTokenRef.current += 1;
            diagnosingRef.current = false;
            setDiagnosing(false);
            setDiagnosisError(null);
            if (runDetailRef.current?.run_id === event.run_id) {
              detailVersionRef.current += 1;
              setRunDetail((prev) =>
                prev && prev.run_id === event.run_id
                  ? { ...prev, diagnosis_status: "completed", latest_diagnosis: event.payload }
                  : prev,
              );
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
          void refreshRuns();
          break;
        }
        case "doctor.failed": {
          if (event.run_id === selected) {
            diagnosisTokenRef.current += 1;
            diagnosingRef.current = false;
            setDiagnosing(false);
            setDiagnosisError(`${event.payload.error_code}: ${event.payload.message}`);
            if (runDetailRef.current?.run_id === event.run_id) {
              detailVersionRef.current += 1;
              setRunDetail((prev) =>
                prev && prev.run_id === event.run_id
                  ? { ...prev, diagnosis_status: "failed" }
                  : prev,
              );
            } else {
              setDetailReloadTick((tick) => tick + 1);
            }
          }
          void refreshRuns();
          break;
        }
        case "workbench.completed": {
          void refreshRuns();
          break;
        }
        default:
          break;
      }
    },
    [refreshRuns],
  );

  return {
    health,
    settings,
    presets,
    presetProfiles,
    runs,
    runsLoaded,
    selectedRunId,
    runDetail,
    runLoading,
    runError,
    bootstrapError,
    loadingDemo,
    creatingRun,
    deletingRun,
    diagnosing,
    diagnosisError,
    settingsSaving,
    settingsError,
    bootstrap,
    refreshRuns,
    selectRun,
    reloadDetail,
    loadDemo,
    createNewRun,
    deleteSelectedRun,
    saveSettings,
    clearSettingsError,
    startDiagnosis,
    applyEvent,
  };
}
