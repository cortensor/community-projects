import { useState, type CSSProperties } from "react";
import {
  AlertCircle,
  Database,
  FileCode2,
  Loader2,
  Sparkles,
  Stethoscope,
  Wrench,
} from "lucide-react";
import type { DiagnosisReport, TraceRunDetail } from "../types/api";
import {
  formatPctValue,
  formatTokens,
  formatTimestamp,
  healthTone,
} from "../lib/format";

interface DoctorPanelProps {
  run: TraceRunDetail | null;
  diagnosing: boolean;
  error: string | null;
  onDiagnose: (exportPatch: boolean) => void;
}

interface ScoreStyle extends CSSProperties {
  "--score"?: number;
}

function DoctorReportView({ report, updatedAt }: { report: DiagnosisReport; updatedAt: string | null }) {
  const tone = healthTone(report.health_score);
  const causes = [...report.root_causes].sort((a, b) => b.impact_tokens - a.impact_tokens);
  const recommendations = [...report.recommendations].sort((a, b) => {
    if (a.priority !== b.priority) {
      return a.priority - b.priority;
    }
    return b.expected_token_saving_pct - a.expected_token_saving_pct;
  });
  const ringStyle: ScoreStyle = { "--score": Math.min(100, Math.max(0, report.health_score)) };

  return (
    <div className="doctor-report">
      <section className="doctor-hero">
        <div className={`score-ring tone-${tone}`} style={ringStyle} aria-label={`Health score ${report.health_score}`}>
          <div className="score-ring-inner">
            <span className="score-number num">{report.health_score}</span>
            <span className="score-denom">/ 100</span>
          </div>
        </div>
        <div className="doctor-hero-body">
          <div className="eyebrow">
            OpenMinion Diagnosis Report · {updatedAt ? formatTimestamp(updatedAt) : report.run_id}
          </div>
          <p className="doctor-summary">{report.executive_summary}</p>
        </div>
      </section>

      <div className="audit-grid">
        <section className="audit-card">
          <div className="audit-card-head">
            <span className="audit-icon audit-icon-cache">
              <Database size={16} />
            </span>
            <div>
              <h4 className="audit-title">Prompt Cache Audit</h4>
              <span className="audit-sub">Cache Audit Subagent</span>
            </div>
          </div>
          <p className="audit-text">
            {report.cache_audit_summary.trim().length > 0
              ? report.cache_audit_summary
              : "This subagent returned no additional cache audit findings."}
          </p>
        </section>
        <section className="audit-card">
          <div className="audit-card-head">
            <span className="audit-icon audit-icon-tools">
              <Wrench size={16} />
            </span>
            <div>
              <h4 className="audit-title">Tool Call Audit</h4>
              <span className="audit-sub">Tool Audit Subagent</span>
            </div>
          </div>
          <p className="audit-text">
            {report.tool_audit_summary.trim().length > 0
              ? report.tool_audit_summary
              : "This subagent returned no additional tool audit findings."}
          </p>
        </section>
      </div>

      <section className="doctor-section">
        <h4 className="doctor-section-title">Root Causes (ranked by token impact)</h4>
        {causes.length > 0 ? (
          <ol className="cause-list">
            {causes.map((cause, index) => (
              <li key={`${cause.category}-${cause.call_index}-${index}`} className="cause-item">
                <div className="cause-head">
                  <span className="cause-rank num">#{index + 1}</span>
                  <span className="code-chip">{cause.category}</span>
                  <span className="cause-call">Call #{cause.call_index}</span>
                  <span className="cause-impact num">
                    ~{formatTokens(cause.impact_tokens)} tokens impacted
                  </span>
                </div>
                <p className="cause-text">{cause.explanation}</p>
              </li>
            ))}
          </ol>
        ) : (
          <div className="muted-line">No explicit root causes reported.</div>
        )}
      </section>

      <section className="doctor-section">
        <h4 className="doctor-section-title">Recommendations (ranked by priority)</h4>
        {recommendations.length > 0 ? (
          <ol className="rec-list">
            {recommendations.map((rec, index) => (
              <li key={`${rec.priority}-${rec.title}-${index}`} className={`rec-item priority-${Math.min(5, Math.max(1, rec.priority))}`}>
                <div className="rec-head">
                  <span className="priority-badge">P{rec.priority}</span>
                  <span className="rec-title">{rec.title}</span>
                  <span className="rec-saving num">
                    Est. savings {formatPctValue(rec.expected_token_saving_pct, 1)}
                  </span>
                </div>
                <p className="rec-text">{rec.concrete_change}</p>
              </li>
            ))}
          </ol>
        ) : (
          <div className="muted-line">No recommendations returned.</div>
        )}
      </section>

      <footer className="evidence-footer">
        <div className="evidence-title">
          <FileCode2 size={14} />
          Diagnostic Evidence Metadata
        </div>
        <div className="evidence-grid">
          <div className="evidence-cell">
            <span className="evidence-label">openminion_session_id</span>
            <code className="evidence-value">{report.openminion_session_id ?? "—"}</code>
          </div>
          <div className="evidence-cell">
            <span className="evidence-label">openminion_run_id</span>
            <code className="evidence-value">{report.openminion_run_id ?? "—"}</code>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function DoctorPanel({ run, diagnosing, error, onDiagnose }: DoctorPanelProps) {
  const [exportPatch, setExportPatch] = useState(false);
  const report = run?.latest_diagnosis ?? null;

  return (
    <div className="doctor-panel">
      <section className="doctor-actions">
        <div className="doctor-actions-copy">
          <h3 className="card-title">
            <Stethoscope size={16} />
            OpenMinion AI Doctor
          </h3>
          <p className="card-hint">
            Dispatch the Cache Audit and Tool Audit OpenMinion subagents to generate a structured optimization plan for the current run.
          </p>
        </div>
        <div className="doctor-actions-controls">
          <label className={`checkbox-label ${diagnosing ? "is-disabled" : ""}`}>
            <input
              type="checkbox"
              checked={exportPatch}
              disabled={diagnosing || !run}
              onChange={(event) => setExportPatch(event.target.checked)}
            />
            <span>Export optimization patch (triggers approval)</span>
          </label>
          <button
            type="button"
            className="btn btn-accent"
            disabled={!run || diagnosing}
            onClick={() => onDiagnose(exportPatch)}
          >
            {diagnosing ? <Loader2 size={16} className="spin" /> : <Sparkles size={16} />}
            {diagnosing ? "AI Doctor diagnosing..." : "Run AI Doctor"}
          </button>
        </div>
      </section>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          <AlertCircle size={16} />
          <span>Diagnosis failed: {error}</span>
        </div>
      ) : null}

      {diagnosing ? (
        <div className="doctor-running">
          <Loader2 size={16} className="spin" />
          <span>OpenMinion AI Doctor is diagnosing: Cache Audit and Tool Audit subagents running...</span>
        </div>
      ) : null}

      {report ? (
        <DoctorReportView report={report} updatedAt={run?.updated_at ?? null} />
      ) : !diagnosing ? (
        <div className="doctor-empty">
          <div className="doctor-empty-icon">
            <Stethoscope size={22} />
          </div>
          <div>
            <h4>No diagnosis report yet</h4>
            <p>
              Click the button above to have OpenMinion AI Doctor inspect this run's cache hit curve, context bloat, and tool call trace, then produce an optimization plan with token-savings estimates.
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
