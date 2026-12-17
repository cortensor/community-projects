import { useRef } from "react";
import type { EChartsOption } from "echarts";
import type { LLMCallRecord } from "../types/api";
import type { Theme } from "../lib/format";
import { escapeHtml, formatPercent, formatTokens } from "../lib/format";
import { TOOLTIP_CLASS, readChartPalette } from "../lib/chartTheme";
import { extractDataIndex, useEChart } from "../lib/useEChart";

interface CacheChartProps {
  calls: LLMCallRecord[];
  theme: Theme;
  onSelectCall: (callIndex: number) => void;
  onOpenDiff: (callIndex: number) => void;
}

function hitPercent(call: LLMCallRecord): number {
  const clamped = Math.min(1, Math.max(0, call.cache_hit_ratio));
  return Math.round(clamped * 1000) / 10;
}

function buildTooltip(calls: LLMCallRecord[], dataIndex: number): string {
  const call = calls[dataIndex];
  if (!call) {
    return "";
  }
  const diff = call.cache_diff;
  const diffHtml = diff
    ? `<div class="xray-tip-alert">Cache prefix busted at char ${diff.lcp_char_offset} (${escapeHtml(
        diff.divergence_section,
      )}), wasting ~${formatTokens(diff.estimated_wasted_tokens)} tokens · Click the red dot for the diff</div>`
    : "";
  return [
    `<div class="xray-tip">`,
    `<div class="xray-tip-title">Call #${call.call_index} · Hit rate ${formatPercent(call.cache_hit_ratio, 0)}</div>`,
    `<div class="xray-tip-note">Cache reuse ${formatTokens(call.cached_input_tokens)} / ${formatTokens(
      call.input_tokens,
    )} tokens</div>`,
    diffHtml,
    `</div>`,
  ].join("");
}

function buildOption(calls: LLMCallRecord[]): EChartsOption {
  const palette = readChartPalette();
  const hits = calls.map(hitPercent);
  const busts = calls.map((call) => (call.cache_diff ? hitPercent(call) : null));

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
      axisPointer: { type: "line", lineStyle: { color: palette.accent, type: "dashed" } },
      formatter: (params: unknown) => buildTooltip(calls, extractDataIndex(params)),
    },
    grid: { left: 46, right: 20, top: 14, bottom: 26 },
    xAxis: {
      type: "category",
      data: calls.map((call) => `#${call.call_index}`),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: palette.borderSubtle } },
      axisLabel: { color: palette.textSecondary, fontSize: 11 },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      interval: 25,
      axisLabel: { color: palette.textSecondary, fontSize: 11, formatter: "{value}%" },
      splitLine: { lineStyle: { color: palette.gridLine, type: "dashed" } },
    },
    series: [
      {
        name: "Cache Hit Rate",
        type: "line",
        smooth: 0.25,
        connectNulls: false,
        symbol: "circle",
        symbolSize: 7,
        lineStyle: { width: 2.5, color: palette.accent },
        itemStyle: { color: palette.accent, borderColor: palette.surface, borderWidth: 1.5 },
        areaStyle: { color: palette.accentSoft },
        data: hits,
      },
      {
        name: "Cache Bust",
        type: "line",
        smooth: false,
        connectNulls: false,
        symbol: "circle",
        symbolSize: 13,
        lineStyle: { width: 0, opacity: 0 },
        itemStyle: { color: palette.danger, borderColor: palette.surface, borderWidth: 2 },
        emphasis: { scale: 1.25 },
        z: 5,
        data: busts,
      },
    ],
  };
}

export function CacheChart({ calls, theme, onSelectCall, onOpenDiff }: CacheChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  useEChart(containerRef, () => buildOption(calls), [calls, theme], (dataIndex) => {
    const call = calls[dataIndex];
    if (!call) {
      return;
    }
    if (call.cache_diff) {
      onOpenDiff(call.call_index);
    } else {
      onSelectCall(call.call_index);
    }
  });

  return (
    <div className="chart-wrap">
      <div className="chart-legend" aria-hidden="true">
        <span className="chart-legend-item">
          <span className="legend-swatch legend-swatch-accent" />
          Cache Hit Rate
        </span>
        <span className="chart-legend-item">
          <span className="legend-swatch legend-swatch-danger" />
          Cache Bust (click a red dot for the diff)
        </span>
      </div>
      <div
        ref={containerRef}
        className="chart-box chart-box-cache"
        role="img"
        aria-label="Line chart of prompt cache hit rate by call"
      />
    </div>
  );
}
