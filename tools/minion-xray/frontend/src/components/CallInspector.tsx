import { GitCompareArrows, Wrench } from "lucide-react";
import type { LLMCallRecord } from "../types/api";
import {
  PROTOCOL_LABELS,
  SEGMENT_LABELS,
  formatMs,
  formatPercent,
  formatTimestamp,
  formatTokens,
  formatUsd,
} from "../lib/format";

interface CallInspectorProps {
  call: LLMCallRecord;
  onOpenDiff: (callIndex: number) => void;
}

export function CallInspector({ call, onOpenDiff }: CallInspectorProps) {
  const usageIsProvider = call.usage_source === "provider";
  return (
    <div className="call-inspector">
      <div className="call-inspector-head">
        <div className="call-inspector-title">
          <span className="call-index-badge">#{call.call_index}</span>
          <div>
            <div className="call-model">{call.model}</div>
            <div className="call-subtle">
              {PROTOCOL_LABELS[call.protocol]} · {formatTimestamp(call.ts)} · HTTP {call.status_code}
            </div>
          </div>
        </div>
        <span
          className={`usage-badge ${usageIsProvider ? "usage-provider" : "usage-estimated"}`}
          title={
            usageIsProvider
              ? "Token usage reported directly by the provider usage field"
              : "Provider omitted usage; estimated by X-Ray from context segments"
          }
        >
          {usageIsProvider ? "usage · provider" : "usage · estimated"}
        </span>
      </div>

      <div className="metric-strip">
        <div className="metric-cell">
          <span className="metric-label">Latency</span>
          <span className="metric-value">{formatMs(call.latency_ms)}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">TTFT</span>
          <span className="metric-value">{formatMs(call.ttft_ms)}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Input Tokens</span>
          <span className="metric-value">{formatTokens(call.input_tokens)}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Output Tokens</span>
          <span className="metric-value">{formatTokens(call.output_tokens)}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Cache Hit</span>
          <span className="metric-value">{formatPercent(call.cache_hit_ratio, 0)}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Est. Cost</span>
          <span className="metric-value">{formatUsd(call.estimated_cost_usd)}</span>
        </div>
      </div>

      <div className="section-subhead">
        <span>Context Segment Share</span>
        <span className="section-subtle">
          {formatTokens(call.input_tokens)} input tokens · {call.segments.length} segments
        </span>
      </div>

      <div className="segment-bar" role="img" aria-label="Context segment share bar for this call">
        {call.segments.map((segment, index) => {
          const width = Math.max(0, Math.min(100, segment.share_ratio * 100));
          if (width <= 0) {
            return null;
          }
          return (
            <div
              key={`${segment.kind}-${index}`}
              className={`segment-bar-part seg-bg-${segment.kind}`}
              style={{ width: `${width}%` }}
              title={`${SEGMENT_LABELS[segment.kind]} · ${segment.label}: ${formatTokens(
                segment.estimated_tokens,
              )} tokens (${formatPercent(segment.share_ratio, 1)})`}
            />
          );
        })}
      </div>

      <div className="segment-list">
        {call.segments.map((segment, index) => (
          <div key={`${segment.kind}-${index}`} className="segment-row">
            <div className="segment-row-top">
              <span className="segment-row-name">
                <span className={`legend-swatch seg-bg-${segment.kind}`} />
                <span className="segment-kind">{SEGMENT_LABELS[segment.kind]}</span>
                <span className="segment-label">{segment.label}</span>
              </span>
              <span className="segment-row-metrics num">
                {formatTokens(segment.estimated_tokens)} tokens · {formatPercent(segment.share_ratio, 1)}
              </span>
            </div>
            <div className="segment-preview" title={segment.preview}>
              {segment.preview.length > 0 ? segment.preview : "(no preview)"}
            </div>
          </div>
        ))}
      </div>

      <div className="section-subhead">
        <span>Tool Calls</span>
        <span className="section-subtle">{call.tool_calls.length} calls</span>
      </div>
      {call.tool_calls.length > 0 ? (
        <div className="tool-chip-row">
          {call.tool_calls.map((tool, index) => (
            <span key={`${tool}-${index}`} className="tool-chip">
              <Wrench size={12} />
              {tool}
            </span>
          ))}
        </div>
      ) : (
        <div className="muted-line">No tool calls in this call</div>
      )}

      <div className="call-inspector-foot">
        {call.cache_diff ? (
          <button
            type="button"
            className="btn btn-danger-outline"
            onClick={() => onOpenDiff(call.call_index)}
          >
            <GitCompareArrows size={15} />
            View Cache Bust Diff (~{formatTokens(call.cache_diff.estimated_wasted_tokens)} tokens wasted)
          </button>
        ) : (
          <span className="muted-line">No cache prefix divergence detected in this call</span>
        )}
      </div>
    </div>
  );
}
