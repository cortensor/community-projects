import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
  RefreshCw,
  X,
} from "lucide-react";
import type { ProviderSettings, WSEvent } from "./types/api";
import type { Theme } from "./lib/format";
import {
  THEME_STORAGE_KEY,
  readInitialTheme,
  type ToastKind,
  type ToastMessage,
} from "./lib/traceHelpers";
import { selectRunWorkbench } from "./lib/workbenchState";
import { useEventSocket } from "./hooks/useEventSocket";
import { useTraceWorkspace } from "./hooks/useTraceWorkspace";
import { useWorkbenchController } from "./hooks/useWorkbenchController";
import { TopBar } from "./components/TopBar";
import { SettingsModal } from "./components/SettingsModal";
import { WorkbenchPane } from "./components/WorkbenchPane";
import { XRayPane } from "./components/XRayPane";
import { EmptyGuide } from "./components/EmptyGuide";

export default function App() {
  const workspace = useTraceWorkspace();
  const {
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
  } = workspace;

  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const toastSeqRef = useRef(0);
  const [theme, setTheme] = useState<Theme>(readInitialTheme);
  const [settingsOpen, setSettingsOpen] = useState(false);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Storage may be unavailable; theme still applies for this session.
    }
  }, [theme]);

  const toggleTheme = useCallback((): void => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }, []);

  const dismissToast = useCallback((id: number): void => {
    setToasts((prev) => prev.filter((toast) => toast.id !== id));
  }, []);

  const notify = useCallback((kind: ToastKind, text: string): void => {
    toastSeqRef.current += 1;
    const id = toastSeqRef.current;
    setToasts((prev) => [...prev.slice(-3), { id, kind, text }]);
    window.setTimeout(
      () => {
        setToasts((prev) => prev.filter((toast) => toast.id !== id));
      },
      kind === "error" ? 7000 : 4000,
    );
  }, []);

  const handleRunsChanged = useCallback((): void => {
    void refreshRuns();
  }, [refreshRuns]);

  const workbench = useWorkbenchController({
    selectedRunId,
    permissionMode: settings?.permission_mode ?? "ask",
    onSelectRun: selectRun,
    onRunsChanged: handleRunsChanged,
    onNotify: notify,
  });
  const { handleEvent: handleWorkbenchEvent, hydrateSession } = workbench;

  const handleWsEvent = useCallback(
    (event: WSEvent): void => {
      handleWorkbenchEvent(event);
      applyEvent(event);
    },
    [handleWorkbenchEvent, applyEvent],
  );

  const wsStatus = useEventSocket(handleWsEvent);

  useEffect(() => {
    if (runDetail !== null && runDetail.session_id.length > 0) {
      hydrateSession(runDetail.run_id, runDetail.session_id);
    }
  }, [runDetail, hydrateSession]);

  const handleLoadDemo = useCallback((): void => {
    void loadDemo().then((error) => {
      if (error !== null) {
        notify("error", `Failed to load offline demo: ${error}`);
      } else {
        notify("success", "Offline demo loaded: demo-bloat-tax");
      }
    });
  }, [loadDemo, notify]);

  const handleCreateRun = useCallback((): void => {
    void createNewRun().then((error) => {
      if (error !== null) {
        notify("error", `Failed to create run: ${error}`);
      } else {
        notify("success", "New trace run created");
      }
    });
  }, [createNewRun, notify]);

  const handleDeleteRun = useCallback((): void => {
    void deleteSelectedRun().then((error) => {
      if (error !== null) {
        notify("error", `Failed to delete run: ${error}`);
      } else {
        notify("success", "Current trace run deleted");
      }
    });
  }, [deleteSelectedRun, notify]);

  const handleOpenSettings = useCallback((): void => {
    if (settings === null) {
      notify("error", "Settings not loaded yet; try again shortly");
      void bootstrap();
      return;
    }
    clearSettingsError();
    setSettingsOpen(true);
  }, [settings, notify, bootstrap, clearSettingsError]);

  const handleCloseSettings = useCallback((): void => {
    if (!settingsSaving) {
      clearSettingsError();
      setSettingsOpen(false);
    }
  }, [settingsSaving, clearSettingsError]);

  const handleSaveSettings = useCallback(
    (payload: ProviderSettings): void => {
      void saveSettings(payload).then((ok) => {
        if (ok) {
          clearSettingsError();
          setSettingsOpen(false);
          notify("success", "Model settings saved");
        }
      });
    },
    [saveSettings, notify, clearSettingsError],
  );

  const handleDiagnose = useCallback(
    (exportPatch: boolean): void => {
      void startDiagnosis(exportPatch).then((error) => {
        if (error !== null) {
          notify("error", `AI Doctor diagnosis failed: ${error}`);
        } else {
          notify(
            "info",
            exportPatch
              ? "AI Doctor diagnosis started; exporting the optimization patch will request approval on the left"
              : "OpenMinion AI Doctor diagnosis started",
          );
        }
      });
    },
    [startDiagnosis, notify],
  );

  const handleFocusComposer = useCallback((): void => {
    const input = document.getElementById("workbench-input");
    if (input instanceof HTMLTextAreaElement) {
      input.focus();
      input.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, []);

  const selectedRunWorkbench = selectRunWorkbench(workbench.state, selectedRunId);
  const selectedRunTitle =
    runs.find((run) => run.run_id === selectedRunId)?.title ??
    (runDetail !== null && runDetail.run_id === selectedRunId ? runDetail.title : null);

  return (
    <div className="app-shell">
      <TopBar
        health={health}
        settings={settings}
        presets={presets}
        presetProfiles={presetProfiles}
        runs={runs}
        selectedRunId={selectedRunId}
        theme={theme}
        wsStatus={wsStatus}
        loadingDemo={loadingDemo}
        creatingRun={creatingRun}
        deletingRun={deletingRun}
        onSelectRun={selectRun}
        onCreateRun={handleCreateRun}
        onDeleteRun={handleDeleteRun}
        onLoadDemo={handleLoadDemo}
        onOpenSettings={handleOpenSettings}
        onToggleTheme={toggleTheme}
      />

      {bootstrapError !== null ? (
        <div className="app-banner" role="status">
          <AlertTriangle size={15} />
          <span className="app-banner-text">Backend not fully ready: {bootstrapError}</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => void bootstrap()}
          >
            <RefreshCw size={13} />
            Retry connection
          </button>
        </div>
      ) : null}

      <main className="workspace">
        <section className="workspace-left" aria-label="OpenMinion Workbench">
          <WorkbenchPane
            runId={selectedRunId}
            runTitle={selectedRunTitle}
            workbench={selectedRunWorkbench}
            permissionMode={settings?.permission_mode ?? null}
            onSend={workbench.sendTurn}
            onDecide={workbench.decideApproval}
            onCancel={workbench.cancelTurn}
          />
        </section>
        <section className="workspace-right" aria-label="X-Ray context analysis and diagnostics">
          {runsLoaded && runs.length === 0 ? (
            <EmptyGuide
              loadingDemo={loadingDemo}
              creatingRun={creatingRun}
              onLoadDemo={handleLoadDemo}
              onCreateRun={handleCreateRun}
              onFocusComposer={handleFocusComposer}
            />
          ) : (
            <XRayPane
              runId={selectedRunId}
              run={runDetail}
              loading={runLoading}
              error={runError}
              theme={theme}
              diagnosing={diagnosing}
              diagnosisError={diagnosisError}
              onDiagnose={handleDiagnose}
              onReload={reloadDetail}
            />
          )}
        </section>
      </main>

      {settingsOpen && settings !== null ? (
        <SettingsModal
          settings={settings}
          presets={presets}
          presetProfiles={presetProfiles}
          saving={settingsSaving}
          error={settingsError}
          onSave={handleSaveSettings}
          onClose={handleCloseSettings}
        />
      ) : null}

      <div className="toast-stack" aria-live="polite">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`toast toast-${toast.kind}`}
            role={toast.kind === "error" ? "alert" : "status"}
          >
            <span className="toast-icon" aria-hidden="true">
              {toast.kind === "success" ? (
                <CheckCircle2 size={15} />
              ) : toast.kind === "error" ? (
                <AlertCircle size={15} />
              ) : (
                <Info size={15} />
              )}
            </span>
            <span className="toast-text">{toast.text}</span>
            <button
              type="button"
              className="toast-close"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(toast.id)}
            >
              <X size={13} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
