import { useState } from "react";
import {
  ChevronDown,
  Cpu,
  Loader2,
  Moon,
  Plus,
  ScanLine,
  Settings,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Sun,
  Trash2,
} from "lucide-react";
import type {
  HealthResponse,
  PresetProfileView,
  ProviderPresetId,
  ProviderPresetInfo,
  ProviderSettingsView,
  TraceRunSummary,
} from "../types/api";
import type { WSConnectionStatus } from "../lib/wsClient";
import type { Theme } from "../lib/format";
import { PERMISSION_LABELS, truncate } from "../lib/format";
import { DiagnosticsPopover } from "./DiagnosticsPopover";

interface TopBarProps {
  health: HealthResponse | null;
  settings: ProviderSettingsView | null;
  presets: ProviderPresetInfo[];
  presetProfiles: Partial<Record<ProviderPresetId, PresetProfileView>>;
  runs: TraceRunSummary[];
  selectedRunId: string | null;
  theme: Theme;
  wsStatus: WSConnectionStatus;
  loadingDemo: boolean;
  creatingRun: boolean;
  deletingRun: boolean;
  onSelectRun: (runId: string | null) => void;
  onCreateRun: () => void;
  onDeleteRun: () => void;
  onLoadDemo: () => void;
  onOpenSettings: () => void;
  onToggleTheme: () => void;
}

const WS_LABELS: Record<WSConnectionStatus, string> = {
  connected: "Live",
  reconnecting: "Reconnecting...",
  disconnected: "Disconnected",
};

export function TopBar({
  health,
  settings,
  presets,
  presetProfiles,
  runs,
  selectedRunId,
  theme,
  wsStatus,
  loadingDemo,
  creatingRun,
  deletingRun,
  onSelectRun,
  onCreateRun,
  onDeleteRun,
  onLoadDemo,
  onOpenSettings,
  onToggleTheme,
}: TopBarProps) {
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const selectedExists = runs.some((run) => run.run_id === selectedRunId);
  const modelMissing =
    settings !== null && !settings.has_api_key && settings.preset !== "ollama";
  const customLabel = presetProfiles.custom?.custom_label.trim() ?? "";
  const presetLabel =
    settings === null
      ? "Unconfigured"
      : settings.preset === "custom"
        ? customLabel || "Custom"
        : (presets.find((item) => item.preset === settings.preset)?.label ?? settings.preset);

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="brand" title={health ? `Minion X-Ray v${health.version} · OpenMinion ${health.openminion_version}` : "Minion X-Ray"}>
          <span className="brand-mark" aria-hidden="true">
            <ScanLine size={19} />
          </span>
          <span className="brand-text">
            <span className="brand-name">Minion X-Ray</span>
            <span className="brand-sub">OpenMinion Workbench</span>
          </span>
        </div>

        <div className="run-controls">
          <div className="run-select-wrap">
            <select
              className="run-select"
              aria-label="Select trace run"
              value={selectedRunId ?? ""}
              onChange={(event) => onSelectRun(event.target.value === "" ? null : event.target.value)}
            >
              <option value="">Select a trace run...</option>
              {selectedRunId !== null && !selectedExists ? (
                <option value={selectedRunId}>{truncate(selectedRunId, 24)}</option>
              ) : null}
              {runs.map((run) => (
                <option key={run.run_id} value={run.run_id}>
                  {run.title} · {run.source === "demo" ? "Demo" : "Live"} · {run.call_count} calls
                </option>
              ))}
            </select>
            <ChevronDown size={14} className="run-select-chevron" aria-hidden="true" />
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onCreateRun}
            disabled={creatingRun}
          >
            {creatingRun ? <Loader2 size={14} className="spin" /> : <Plus size={14} />}
            New Run
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm btn-delete"
            onClick={onDeleteRun}
            disabled={selectedRunId === null || deletingRun}
            title={selectedRunId === null ? "No run selected" : "Delete current run"}
          >
            {deletingRun ? <Loader2 size={14} className="spin" /> : <Trash2 size={14} />}
            Delete
          </button>
        </div>

        <button
          type="button"
          className="btn btn-demo"
          onClick={onLoadDemo}
          disabled={loadingDemo}
          title="Load the built-in offline traces (cache bust and context bloat demos) and switch to demo-bloat-tax"
        >
          {loadingDemo ? <Loader2 size={15} className="spin" /> : <Sparkles size={15} />}
          {loadingDemo ? "Loading demo..." : "Load Demo"}
        </button>
      </div>

      <div className="topbar-right">
        <div className="status-capsules" aria-label="Current model and permissions">
          <span
            className={`status-capsule ${modelMissing ? "capsule-warn" : ""}`}
            title={modelMissing ? "No API key configured; open Settings to finish setup" : "Current model configuration"}
          >
            <Cpu size={13} />
            <span className="capsule-preset" title={presetLabel}>
              {presetLabel}
            </span>
            <span className="capsule-divider" aria-hidden="true" />
            <span className="capsule-value">{settings?.model ?? "—"}</span>
            {modelMissing ? <span className="capsule-dot" aria-hidden="true" /> : null}
          </span>
          <span className="status-capsule" title="Workbench permission mode">
            <ShieldCheck size={13} />
            <span className="capsule-value">
              {settings ? PERMISSION_LABELS[settings.permission_mode] : "—"}
            </span>
          </span>
        </div>

        <button type="button" className="btn btn-secondary btn-sm" onClick={onOpenSettings}>
          <Settings size={14} />
          Settings
        </button>

        <div className="popover-anchor">
          <button
            type="button"
            className={`btn btn-secondary btn-sm ${diagnosticsOpen ? "is-active" : ""}`}
            onClick={() => setDiagnosticsOpen((open) => !open)}
            aria-expanded={diagnosticsOpen}
            aria-haspopup="dialog"
          >
            <Stethoscope size={14} />
            Runtime Diagnostics
          </button>
          {diagnosticsOpen ? (
            <DiagnosticsPopover onClose={() => setDiagnosticsOpen(false)} />
          ) : null}
        </div>

        <span
          className={`ws-pill ws-${wsStatus}`}
          title="WebSocket /ws/events live connection status"
          role="status"
        >
          <span className="ws-dot" aria-hidden="true" />
          {WS_LABELS[wsStatus]}
        </span>

        <button
          type="button"
          className="icon-btn theme-toggle"
          onClick={onToggleTheme}
          title={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
          aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
        >
          {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
        </button>
      </div>
    </header>
  );
}
