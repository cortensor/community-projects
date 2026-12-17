import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  Eye,
  EyeOff,
  Info,
  KeyRound,
  Loader2,
  RotateCcw,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import type {
  PermissionMode,
  PresetProfileView,
  ProviderPresetId,
  ProviderPresetInfo,
  ProviderSettings,
  ProviderSettingsView,
} from "../types/api";

interface SettingsModalProps {
  settings: ProviderSettingsView;
  presets: ProviderPresetInfo[];
  presetProfiles?: Partial<Record<ProviderPresetId, PresetProfileView>>;
  saving: boolean;
  error: string | null;
  onSave: (payload: ProviderSettings) => void;
  onClose: () => void;
}

interface PresetDraft {
  model: string;
  upstream_base_url: string;
  custom_label: string;
  api_key: string;
}

const PERMISSION_OPTIONS: Array<{ value: PermissionMode; label: string; desc: string }> = [
  { value: "ask", label: "Ask Every Time (ask)", desc: "Show an approval card before each tool call; choose Allow Once or Deny" },
  { value: "read_only", label: "Read-Only (read_only)", desc: "Allow reads and searches only; block file writes and mutations" },
  { value: "workspace_auto", label: "Workspace Auto (workspace_auto)", desc: "Auto-approve routine tool calls inside the workspace to reduce interruptions" },
];

function emptyDraft(info: ProviderPresetInfo | undefined): PresetDraft {
  return {
    model: info?.default_model ?? "",
    upstream_base_url: info?.upstream_base_url ?? "",
    custom_label: "",
    api_key: "",
  };
}

function initialDraftForPreset(
  presetId: ProviderPresetId,
  info: ProviderPresetInfo | undefined,
  settings: ProviderSettingsView,
  presetProfiles: Partial<Record<ProviderPresetId, PresetProfileView>>,
): PresetDraft {
  const fallback = emptyDraft(info);
  const saved = presetProfiles[presetId];
  if (presetId === settings.preset) {
    return {
      model: settings.model,
      upstream_base_url: settings.upstream_base_url,
      custom_label: saved?.custom_label ?? "",
      api_key: "",
    };
  }
  if (saved !== undefined) {
    return {
      model: saved.model.trim().length > 0 ? saved.model : fallback.model,
      upstream_base_url:
        saved.upstream_base_url.trim().length > 0
          ? saved.upstream_base_url
          : fallback.upstream_base_url,
      custom_label: saved.custom_label,
      api_key: "",
    };
  }
  return fallback;
}

function buildInitialDrafts(
  settings: ProviderSettingsView,
  presets: ProviderPresetInfo[],
  presetProfiles: Partial<Record<ProviderPresetId, PresetProfileView>>,
): Record<string, PresetDraft> {
  const drafts: Record<string, PresetDraft> = {};
  for (const info of presets) {
    drafts[info.preset] = initialDraftForPreset(info.preset, info, settings, presetProfiles);
  }
  if (drafts[settings.preset] === undefined) {
    drafts[settings.preset] = initialDraftForPreset(
      settings.preset,
      undefined,
      settings,
      presetProfiles,
    );
  }
  return drafts;
}

export function SettingsModal({
  settings,
  presets,
  presetProfiles = {},
  saving,
  error,
  onSave,
  onClose,
}: SettingsModalProps) {
  const [preset, setPreset] = useState<ProviderPresetId>(settings.preset);
  const [drafts, setDrafts] = useState<Record<string, PresetDraft>>(() =>
    buildInitialDrafts(settings, presets, presetProfiles),
  );
  const [showKey, setShowKey] = useState(false);
  const [workspaceDir, setWorkspaceDir] = useState(settings.workspace_dir);
  const [permissionMode, setPermissionMode] = useState<PermissionMode>(settings.permission_mode);
  const [localError, setLocalError] = useState<string | null>(null);
  const [advancedOpen, setAdvancedOpen] = useState<boolean>(() => {
    const initialPreset = presets.find((item) => item.preset === settings.preset);
    return (
      settings.preset !== "custom" &&
      initialPreset !== undefined &&
      settings.upstream_base_url.trim() !== initialPreset.upstream_base_url.trim()
    );
  });
  const backdropPressRef = useRef(false);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape" && !saving) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose, saving]);

  const selectedPreset = presets.find((item) => item.preset === preset) ?? null;
  const currentDraft: PresetDraft =
    drafts[preset] ??
    initialDraftForPreset(preset, selectedPreset ?? undefined, settings, presetProfiles);
  const activeProfile = presetProfiles[preset];
  const activeHasApiKey =
    activeProfile !== undefined
      ? activeProfile.has_api_key
      : preset === settings.preset
        ? settings.has_api_key
        : false;
  const activeApiKeyMasked =
    activeProfile !== undefined
      ? activeProfile.api_key_masked
      : preset === settings.preset
        ? settings.api_key_masked
        : "";

  const updateDraft = (patch: Partial<PresetDraft>): void => {
    setLocalError(null);
    setDrafts((prev) => {
      const existing =
        prev[preset] ??
        initialDraftForPreset(preset, selectedPreset ?? undefined, settings, presetProfiles);
      return { ...prev, [preset]: { ...existing, ...patch } };
    });
  };

  const choosePreset = (info: ProviderPresetInfo): void => {
    const targetDraft =
      drafts[info.preset] ??
      initialDraftForPreset(info.preset, info, settings, presetProfiles);
    setPreset(info.preset);
    setAdvancedOpen(
      info.preset !== "custom" &&
        targetDraft.upstream_base_url.trim() !== info.upstream_base_url.trim(),
    );
    setLocalError(null);
  };

  const resetToPresetDefaults = (): void => {
    if (selectedPreset === null) {
      return;
    }
    const info = selectedPreset;
    setDrafts((prev) => {
      const existing = prev[preset] ?? initialDraftForPreset(preset, info, settings, presetProfiles);
      return {
        ...prev,
        [preset]: {
          ...existing,
          model: info.default_model,
          upstream_base_url: info.upstream_base_url,
          custom_label: preset === "custom" ? "" : existing.custom_label,
        },
      };
    });
    setAdvancedOpen(false);
    setLocalError(null);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (saving) {
      return;
    }
    const trimmedModel = currentDraft.model.trim();
    if (trimmedModel.length === 0) {
      setLocalError("Enter a model name (model).");
      return;
    }
    const trimmedUrl = currentDraft.upstream_base_url.trim();
    if (trimmedUrl.length === 0) {
      setLocalError("Enter an upstream Base URL (upstream_base_url).");
      return;
    }
    const normalizedUrl = trimmedUrl.toLowerCase();
    if (!normalizedUrl.startsWith("http://") && !normalizedUrl.startsWith("https://")) {
      setLocalError("Upstream Base URL must start with http:// or https://.");
      return;
    }
    if (workspaceDir.trim().length === 0) {
      setLocalError("Enter the OpenMinion workspace directory (workspace_dir).");
      return;
    }
    setLocalError(null);
    onSave({
      preset,
      model: trimmedModel,
      upstream_base_url: trimmedUrl,
      api_key: currentDraft.api_key.trim(),
      workspace_dir: workspaceDir.trim(),
      permission_mode: permissionMode,
      custom_label: preset === "custom" ? currentDraft.custom_label.trim() : "",
    });
  };

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        backdropPressRef.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        if (backdropPressRef.current && event.target === event.currentTarget && !saving) {
          onClose();
        }
        backdropPressRef.current = false;
      }}
    >
      <form
        className="modal-card settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-modal-title"
        onClick={(event) => event.stopPropagation()}
        onSubmit={handleSubmit}
      >
        <div className="modal-head">
          <div className="modal-title-group">
            <span className="modal-icon">
              <Settings size={18} />
            </span>
            <div>
              <h2 id="settings-modal-title" className="modal-title">
                Model &amp; Permission Settings
              </h2>
              <p className="modal-subtitle">
                Configure the model provider, API key, workspace directory, and tool permissions for OpenMinion.
              </p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={saving}
            aria-label="Close settings"
          >
            <X size={18} />
          </button>
        </div>

        <div className="modal-body settings-body">
          <section className="form-section">
            <div className="form-label-row">
              <label className="form-label">Model Provider Preset</label>
              <span className="form-hint">Each preset keeps its own model, URL, and API key draft</span>
            </div>
            <div className="preset-grid" role="radiogroup" aria-label="Model provider presets">
              {presets.map((info) => {
                const active = info.preset === preset;
                const cardDraft =
                  drafts[info.preset] ??
                  initialDraftForPreset(info.preset, info, settings, presetProfiles);
                const cardTitle =
                  info.preset === "custom"
                    ? cardDraft.custom_label.trim() || info.label
                    : info.label;
                const cardModel = cardDraft.model.trim() || info.default_model || "Custom model";
                return (
                  <button
                    key={info.preset}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    className={`preset-option ${active ? "is-selected" : ""}`}
                    disabled={saving}
                    onClick={() => choosePreset(info)}
                  >
                    <span className="preset-name" title={cardTitle}>
                      {cardTitle}
                    </span>
                    <span className="preset-model" title={cardModel}>
                      {cardModel}
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <div className="form-grid">
            <div className="form-field">
              <label className="form-label" htmlFor="settings-model">
                Model Name (model)
              </label>
              <input
                id="settings-model"
                className="text-input"
                type="text"
                value={currentDraft.model}
                disabled={saving}
                placeholder={selectedPreset?.default_model || "e.g. deepseek-chat"}
                onChange={(event) => updateDraft({ model: event.target.value })}
              />
              {preset === "opencode_go" ? (
                <div className="preset-hint">
                  <Info size={13} aria-hidden="true" />
                  <span>
                    OpenCode Go OpenAI-compatible gateway (supports deepseek-v4.1-flash, glm-5.3,
                    kimi-k3, etc.; x-opencode-session is injected automatically by the local proxy).
                  </span>
                </div>
              ) : null}
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="settings-workspace">
                Workspace Directory (workspace_dir)
              </label>
              <input
                id="settings-workspace"
                className="text-input mono-input"
                type="text"
                value={workspaceDir}
                disabled={saving}
                placeholder="Directory the OpenMinion agent can operate in"
                onChange={(event) => {
                  setLocalError(null);
                  setWorkspaceDir(event.target.value);
                }}
              />
            </div>

            {preset === "custom" ? (
              <div className="form-field form-field-full">
                <div className="custom-provider-row">
                  <div className="form-field">
                    <label className="form-label" htmlFor="settings-custom-label">
                      Custom Provider Name (optional)
                    </label>
                    <input
                      id="settings-custom-label"
                      className="text-input"
                      type="text"
                      value={currentDraft.custom_label}
                      disabled={saving}
                      placeholder="e.g. My Gateway"
                      onChange={(event) => updateDraft({ custom_label: event.target.value })}
                    />
                  </div>
                  <div className="form-field">
                    <label className="form-label" htmlFor="settings-custom-upstream">
                      Upstream Base URL (upstream_base_url)
                    </label>
                    <input
                      id="settings-custom-upstream"
                      className="text-input mono-input"
                      type="text"
                      value={currentDraft.upstream_base_url}
                      disabled={saving}
                      placeholder="https://api.example.com/v1"
                      onChange={(event) => updateDraft({ upstream_base_url: event.target.value })}
                    />
                  </div>
                </div>
                <div className="custom-provider-foot">
                  <span className="form-hint">
                    Base URL must start with http:// or https://; the custom name appears in the top bar.
                  </span>
                  <button
                    type="button"
                    className="reset-default-btn"
                    onClick={resetToPresetDefaults}
                    disabled={saving || selectedPreset === null}
                  >
                    <RotateCcw size={12} aria-hidden="true" />
                    Reset to preset default
                  </button>
                </div>
              </div>
            ) : null}

            <div className="form-field form-field-full">
              <label className="form-label" htmlFor="settings-api-key">
                API Key
              </label>
              <div className="key-input-wrap">
                <KeyRound size={15} className="key-input-icon" aria-hidden="true" />
                <input
                  id="settings-api-key"
                  className="text-input key-input"
                  type={showKey ? "text" : "password"}
                  value={currentDraft.api_key}
                  disabled={saving}
                  autoComplete="off"
                  placeholder={
                    activeHasApiKey
                      ? `Leave blank to keep the current key${
                          activeApiKeyMasked ? ` (${activeApiKeyMasked})` : ""
                        }`
                      : `Enter API key${
                          selectedPreset?.api_key_env
                            ? ` (env: ${selectedPreset.api_key_env})`
                            : ""
                        }`
                  }
                  onChange={(event) => updateDraft({ api_key: event.target.value })}
                />
                <button
                  type="button"
                  className="icon-btn key-toggle"
                  onClick={() => setShowKey((visible) => !visible)}
                  aria-label={showKey ? "Hide API key" : "Show API key"}
                  title={showKey ? "Hide" : "Show"}
                >
                  {showKey ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
              {activeHasApiKey ? (
                <div className="key-configured-hint">
                  <CheckCircle2 size={14} />
                  <span>
                    API key configured
                    {activeApiKeyMasked ? (
                      <>
                        : <code className="code-chip">{activeApiKeyMasked}</code>
                      </>
                    ) : null}
                    . Leave blank to keep the existing key.
                  </span>
                </div>
              ) : (
                <div className="form-hint">
                  No API key configured yet; add one to call models from the selected provider.
                </div>
              )}
            </div>

            <div className="form-field form-field-full">
              <span className="form-label">
                <ShieldCheck size={14} className="inline-icon" />
                Tool Permission Mode (permission_mode)
              </span>
              <div className="mode-options" role="radiogroup" aria-label="Permission mode">
                {PERMISSION_OPTIONS.map((option) => {
                  const active = option.value === permissionMode;
                  return (
                    <label
                      key={option.value}
                      className={`mode-option ${active ? "is-selected" : ""}`}
                    >
                      <input
                        type="radio"
                        name="permission_mode"
                        value={option.value}
                        checked={active}
                        disabled={saving}
                        onChange={() => setPermissionMode(option.value)}
                      />
                      <span className="mode-option-body">
                        <span className="mode-option-label">{option.label}</span>
                        <span className="mode-option-desc">{option.desc}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          </div>

          {preset !== "custom" ? (
            <details
              className="advanced-options"
              open={advancedOpen}
              onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}
            >
              <summary>
                <ChevronDown size={15} className="advanced-chevron" aria-hidden="true" />
                Advanced Options (usually unchanged)
              </summary>
              <div className="advanced-body">
                <div className="advanced-head-row">
                  <label className="form-label" htmlFor="settings-upstream">
                    Upstream Base URL (upstream_base_url)
                  </label>
                  <button
                    type="button"
                    className="reset-default-btn"
                    onClick={resetToPresetDefaults}
                    disabled={saving || selectedPreset === null}
                  >
                    <RotateCcw size={12} aria-hidden="true" />
                    Reset to preset default
                  </button>
                </div>
                <input
                  id="settings-upstream"
                  className="text-input mono-input"
                  type="text"
                  value={currentDraft.upstream_base_url}
                  disabled={saving}
                  placeholder="https://api.example.com/v1"
                  onChange={(event) => updateDraft({ upstream_base_url: event.target.value })}
                />
                <p className="form-hint">
                  Only change this for custom gateways or self-hosted inference endpoints; otherwise keep the preset default.
                </p>
              </div>
            </details>
          ) : null}
        </div>

        {(localError ?? error) ? (
          <div className="modal-error-row">
            <div className="inline-alert inline-alert-error" role="alert">
              <AlertCircle size={15} />
              <span>{localError ?? error}</span>
            </div>
          </div>
        ) : null}

        <div className="modal-foot">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="submit" className="btn btn-accent" disabled={saving}>
            {saving ? <Loader2 size={15} className="spin" /> : <CheckCircle2 size={15} />}
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </form>
    </div>
  );
}
