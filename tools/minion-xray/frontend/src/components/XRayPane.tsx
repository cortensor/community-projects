import { useMemo, useState } from "react";
import {
  AlertCircle,
  Loader2,
  MousePointerClick,
  RefreshCw,
  ScanLine,
  Stethoscope,
} from "lucide-react";
import type { TraceRunDetail } from "../types/api";
import type { Theme } from "../lib/format";
import { CallInspector } from "./CallInspector";
import { CallsList } from "./CallsList";
import { CacheChart } from "./CacheChart";
import { CacheDiffModal } from "./CacheDiffModal";
import { ContextChart } from "./ContextChart";
import { DoctorPanel } from "./DoctorPanel";
import { FindingsList } from "./FindingsList";
import { XRayKpis } from "./XRayKpis";

interface XRayPaneProps {
  runId: string | null;
  run: TraceRunDetail | null;
  loading: boolean;
  error: string | null;
  theme: Theme;
  diagnosing: boolean;
  diagnosisError: string | null;
  onDiagnose: (exportPatch: boolean) => void;
  onReload: () => void;
}

type XRayTab = "xray" | "doctor";

interface SelectionState {
  runKey: string | null;
  callIndex: number | null;
}

export function XRayPane({
  runId,
  run,
  loading,
  error,
  theme,
  diagnosing,
  diagnosisError,
  onDiagnose,
  onReload,
}: XRayPaneProps) {
  const [tab, setTab] = useState<XRayTab>("xray");
  const [selection, setSelection] = useState<SelectionState>({ runKey: null, callIndex: null });
  const [diffRequest, setDiffRequest] = useState<SelectionState>({ runKey: null, callIndex: null });

  const calls = useMemo(
    () => [...(run?.calls ?? [])].sort((a, b) => a.call_index - b.call_index),
    [run?.calls],
  );
  const findings = run?.findings ?? [];

  const defaultCallIndex = useMemo(() => {
    const bust = calls.find((call) => call.cache_diff !== null);
    return (bust ?? calls[calls.length - 1])?.call_index ?? null;
  }, [calls]);

  const selectedCallIndex =
    selection.runKey === runId &&
    selection.callIndex !== null &&
    calls.some((call) => call.call_index === selection.callIndex)
      ? selection.callIndex
      : defaultCallIndex;
  const selectedCall = calls.find((call) => call.call_index === selectedCallIndex) ?? null;

  const diffCall =
    diffRequest.runKey === runId && diffRequest.callIndex !== null
      ? calls.find(
          (call) => call.call_index === diffRequest.callIndex && call.cache_diff !== null,
        ) ?? null
      : null;

  const selectCall = (callIndex: number): void => {
    setSelection({ runKey: runId, callIndex });
  };

  const openDiff = (callIndex: number): void => {
    const call = calls.find((item) => item.call_index === callIndex);
    if (call && call.cache_diff) {
      setSelection({ runKey: runId, callIndex });
      setDiffRequest({ runKey: runId, callIndex });
    }
  };

  const closeDiff = (): void => {
    setDiffRequest({ runKey: null, callIndex: null });
  };

  const doctorBusy = diagnosing || run?.diagnosis_status === "running";

  return (
    <section className="pane pane-xray" aria-label="X-Ray Profiler">
      <header className="pane-head xray-head">
        <div className="pane-title-group">
          <span className="pane-icon pane-icon-xray">
            <ScanLine size={18} />
          </span>
          <div>
            <h2 className="pane-title">X-Ray Profiler</h2>
            <p className="pane-subtitle">Context breakdown · Prompt cache hits · Health findings and AI Doctor</p>
          </div>
          {run ? (
            <span className={`source-badge source-${run.source}`}>
              {run.source === "demo" ? "Offline Demo" : "Live Capture"}
            </span>
          ) : null}
        </div>
        <div className="xray-head-actions">
          <div className="pivot-tabs" role="tablist" aria-label="Right pane view switch">
            <button
              type="button"
              role="tab"
              aria-selected={tab === "xray"}
              className={`pivot-tab ${tab === "xray" ? "is-active" : ""}`}
              onClick={() => setTab("xray")}
            >
              <ScanLine size={14} />
              Call Inspector
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "doctor"}
              className={`pivot-tab ${tab === "doctor" ? "is-active" : ""}`}
              onClick={() => setTab("doctor")}
            >
              <Stethoscope size={14} />
              AI Doctor
              {doctorBusy ? <span className="live-dot" aria-label="Diagnosis in progress" /> : null}
            </button>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onReload}
            disabled={loading || !runId}
            title="Refresh current run"
            aria-label="Refresh current run"
          >
            <RefreshCw size={16} className={loading ? "spin" : ""} />
          </button>
        </div>
      </header>

      <div className="pane-body">
        {error ? (
          <div className="inline-alert inline-alert-error" role="alert">
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        ) : null}

        {!runId ? (
          <div className="pane-empty">
            <div className="pane-empty-icon">
              <ScanLine size={26} />
            </div>
            <h3>No trace run selected</h3>
            <p>
              Pick a run from the top bar, or click Load Demo to import the built-in cache bust and context bloat traces; you can also send a task in the left workbench to capture calls live.
            </p>
          </div>
        ) : loading && !run ? (
          <div className="pane-empty">
            <Loader2 size={24} className="spin" />
            <p>Loading trace run...</p>
          </div>
        ) : !run ? (
          <div className="pane-empty">
            <h3>Unable to load this run</h3>
            <p>{error ?? "No trace data found."}</p>
            <button type="button" className="btn btn-secondary" onClick={onReload}>
              <RefreshCw size={14} />
              Retry
            </button>
          </div>
        ) : tab === "doctor" ? (
          <DoctorPanel
            run={run}
            diagnosing={doctorBusy}
            error={diagnosisError}
            onDiagnose={onDiagnose}
          />
        ) : (
          <div className="xray-content">
            <XRayKpis run={run} />

            {calls.length === 0 ? (
              <div className="pane-empty compact">
                <div className="pane-empty-icon">
                  <MousePointerClick size={22} />
                </div>
                <h3>No LLM calls captured for this run yet</h3>
                <p>Send a task to OpenMinion in the left workbench; call records and token profiles will appear here live.</p>
              </div>
            ) : (
              <>
                <div className="charts-grid">
                  <section className="card chart-card">
                    <div className="card-head">
                      <div>
                        <h3 className="card-title">Context Breakdown &amp; Growth</h3>
                        <p className="card-hint">Stacked segment tokens by call_index · Hover for the largest segment and tool labels</p>
                      </div>
                    </div>
                    <ContextChart calls={calls} theme={theme} onSelectCall={selectCall} />
                  </section>
                  <section className="card chart-card">
                    <div className="card-head">
                      <div>
                        <h3 className="card-title">Prompt Cache Hit Rate</h3>
                        <p className="card-hint">Click a red bust marker to open the Cache Bust Diff</p>
                      </div>
                    </div>
                    <CacheChart
                      calls={calls}
                      theme={theme}
                      onSelectCall={selectCall}
                      onOpenDiff={openDiff}
                    />
                  </section>
                </div>

                <section className="card findings-card">
                  <div className="card-head">
                    <div>
                      <h3 className="card-title">Health Findings</h3>
                      <p className="card-hint">Sorted by severity and wasted tokens · Click a finding to jump to its call</p>
                    </div>
                    <span className="count-badge num">{findings.length}</span>
                  </div>
                  <FindingsList
                    findings={findings}
                    selectedCallIndex={selectedCallIndex}
                    onSelectCall={selectCall}
                  />
                </section>

                <div className="inspect-grid">
                  <section className="card calls-card">
                    <div className="card-head">
                      <div>
                        <h3 className="card-title">Calls</h3>
                        <p className="card-hint">{calls.length} calls · Click to inspect segment details</p>
                      </div>
                    </div>
                    <CallsList
                      calls={calls}
                      selectedCallIndex={selectedCallIndex}
                      onSelectCall={selectCall}
                    />
                  </section>

                  <section className="card inspector-card">
                    <div className="card-head">
                      <div>
                        <h3 className="card-title">Segment Inspector</h3>
                        <p className="card-hint">Prompt segment share, tool calls, and generation latency</p>
                      </div>
                    </div>
                    {selectedCall ? (
                      <CallInspector call={selectedCall} onOpenDiff={openDiff} />
                    ) : (
                      <div className="muted-line inspector-placeholder">
                        Select a call on the left to inspect segment details.
                      </div>
                    )}
                  </section>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {diffCall && diffCall.cache_diff ? (
        <CacheDiffModal diff={diffCall.cache_diff} onClose={closeDiff} />
      ) : null}
    </section>
  );
}
