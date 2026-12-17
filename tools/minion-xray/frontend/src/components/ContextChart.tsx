import { useRef } from "react";
import type { EChartsOption } from "echarts";
import type { LLMCallRecord } from "../types/api";
import type { Theme } from "../lib/format";
import {
  SEGMENT_KINDS,
  SEGMENT_LABELS,
  collectToolLabels,
  escapeHtml,
  formatCompactTokens,
  formatPercent,
  formatTokens,
  largestSegment,
} from "../lib/format";
import { TOOLTIP_CLASS, readChartPalette } from "../lib/chartTheme";
import { extractDataIndex, useEChart } from "../lib/useEChart";

interface ContextChartProps {
  calls: LLMCallRecord[];
  theme: Theme;
  onSelectCall: (callIndex: number) => void;
}

function buildTooltip(calls: LLMCallRecord[], dataIndex: number): string {
  const call = calls[dataIndex];
  if (!call) {
    return "";
  }
  const rows = call.segments
    .filter((segment) => segment.estimated_tokens > 0)
    .map(
      (segment) =>
        `<div class="xray-tip-row"><span class="xray-tip-label"><span class="xray-tip-dot seg-bg-${segment.kind}"></span>${escapeHtml(
          SEGMENT_LABELS[segment.kind],
        )}</span><span class="xray-tip-value">${formatPercent(segment.share_ratio, 0)} · ${formatTokens(
          segment.estimated_tokens,
        )}</span></div>`,
    )
    .join("");
  const largest = largestSegment(call.segments);
  const tools = collectToolLabels(call.segments, call.tool_calls);
  const largestText = largest
    ? `${SEGMENT_LABELS[largest.kind]} · ${escapeHtml(largest.label)} (${formatTokens(largest.estimated_tokens)} tokens)`
    : "—";
  const toolsText = tools.length > 0 ? escapeHtml(tools.join(", ")) : "None";
  return [
    `<div class="xray-tip">`,
    `<div class="xray-tip-title">Call #${call.call_index} · ${formatTokens(call.input_tokens)} input tokens</div>`,
    rows,
    `<div class="xray-tip-divider"></div>`,
    `<div class="xray-tip-note">Largest segment: ${largestText}</div>`,
    `<div class="xray-tip-note">Tool labels: ${toolsText}</div>`,
    `</div>`,
  ].join("");
}

function buildOption(calls: LLMCallRecord[]): EChartsOption {
  const palette = readChartPalette();
  const categories = calls.map((call) => `#${call.call_index}`);
  const series = SEGMENT_KINDS.map((kind) => ({
    name: SEGMENT_LABELS[kind],
    type: "bar" as const,
    stack: "context",
    barMaxWidth: 38,
    emphasis: { focus: "series" as const },
    itemStyle: { color: palette.segment[kind] },
    data: calls.map((call) => {
      const match = call.segments.find((segment) => segment.kind === kind);
      return match ? match.estimated_tokens : 0;
    }),
  }));

  return {
    animationDuration: 320,
    tooltip: {
      trigger: "axis",
      confine: true,
      className: TOOLTIP_CLASS,
      backgroundColor: palette.surface,
      borderColor: palette.borderSubtle,
      borderWidth: 1,
      padding: 0,
      extraCssText: "border-radius: 12px; box-shadow: var(--shadow-tooltip);",
      textStyle: { color: palette.textPrimary, fontSize: 12 },
      axisPointer: { type: "shadow", shadowStyle: { color: palette.accentSoft } },
      formatter: (params: unknown) => buildTooltip(calls, extractDataIndex(params)),
    },
    grid: { left: 54, right: 16, top: 14, bottom: 26 },
    xAxis: {
      type: "category",
      data: categories,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: palette.borderSubtle } },
      axisLabel: { color: palette.textSecondary, fontSize: 11 },
    },
    yAxis: {
      type: "value",
      axisLabel: {
        color: palette.textSecondary,
        fontSize: 11,
        formatter: (value: number) => formatCompactTokens(value),
      },
      splitLine: { lineStyle: { color: palette.gridLine, type: "dashed" } },
    },
    series,
  };
}

export function ContextChart({ calls, theme, onSelectCall }: ContextChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  useEChart(containerRef, () => buildOption(calls), [calls, theme], (dataIndex) => {
    const call = calls[dataIndex];
    if (call) {
      onSelectCall(call.call_index);
    }
  });

  return (
    <div className="chart-wrap">
      <div className="chart-legend" aria-hidden="true">
        {SEGMENT_KINDS.map((kind) => (
          <span key={kind} className="chart-legend-item">
            <span className={`legend-swatch seg-bg-${kind}`} />
            {SEGMENT_LABELS[kind]}
          </span>
        ))}
      </div>
      <div
        ref={containerRef}
        className="chart-box chart-box-context"
        role="img"
        aria-label="Stacked bar chart of context segments by call"
      />
    </div>
  );
}
