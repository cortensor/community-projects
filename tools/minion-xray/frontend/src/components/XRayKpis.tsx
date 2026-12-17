import { ArrowDownUp, Database, DollarSign, HeartPulse } from "lucide-react";
import type { TraceRunDetail } from "../types/api";
import { formatPercent, formatTokens, formatUsd, healthTone } from "../lib/format";

const DIAGNOSIS_LABELS: Record<TraceRunDetail["diagnosis_status"], string> = {
  none: "Not diagnosed",
  running: "Diagnosing",
  completed: "Diagnosed",
  failed: "Diagnosis failed",
};

interface XRayKpisProps {
  run: TraceRunDetail;
}

export function XRayKpis({ run }: XRayKpisProps) {
  const totalTokens = run.input_tokens + run.output_tokens;
  const health = run.health_score;
  const healthClass = health === null ? "none" : healthTone(health);

  return (
    <div className="kpi-grid">
      <article className="kpi-card">
        <div className="kpi-head">
          <span className="kpi-label">Total Tokens (Input / Output)</span>
          <span className="kpi-icon kpi-icon-accent">
            <ArrowDownUp size={15} />
          </span>
        </div>
        <div className="kpi-value num">{formatTokens(totalTokens)}</div>
        <div className="kpi-sub num">
          In {formatTokens(run.input_tokens)} · Out {formatTokens(run.output_tokens)}
        </div>
      </article>
      <article className="kpi-card">
        <div className="kpi-head">
          <span className="kpi-label">Prompt Cache Hit Rate</span>
          <span className="kpi-icon kpi-icon-success">
            <Database size={15} />
          </span>
        </div>
        <div className="kpi-value num">{formatPercent(run.cache_hit_ratio, 1)}</div>
        <div className="kpi-sub num">Saved {formatTokens(run.cached_input_tokens)} tokens</div>
      </article>
      <article className="kpi-card">
        <div className="kpi-head">
          <span className="kpi-label">Estimated Cost (USD)</span>
          <span className="kpi-icon kpi-icon-warn">
            <DollarSign size={15} />
          </span>
        </div>
        <div className="kpi-value num">{formatUsd(run.total_estimated_cost_usd)}</div>
        <div className="kpi-sub">Estimated from model pricing and token usage</div>
      </article>
      <article className={`kpi-card kpi-health tone-${healthClass}`}>
        <div className="kpi-head">
          <span className="kpi-label">Health Score / Findings</span>
          <span className="kpi-icon kpi-icon-health">
            <HeartPulse size={15} />
          </span>
        </div>
        <div className="kpi-value num">
          {health === null ? "—" : health}
          <span className="kpi-unit">/ 100</span>
        </div>
        <div className="kpi-sub num">
          {run.finding_count} findings · {DIAGNOSIS_LABELS[run.diagnosis_status]}
        </div>
      </article>
    </div>
  );
}
