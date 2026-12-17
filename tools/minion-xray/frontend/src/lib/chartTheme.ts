import type { SegmentKind } from "../types/api";

/** Read a design-token CSS custom property from :root so charts follow the active theme. */
export function cssVar(name: string, fallback = "currentColor"): string {
  const styles = getComputedStyle(document.documentElement);
  const value = styles.getPropertyValue(name).trim();
  return value.length > 0 ? value : fallback;
}

export interface ChartPalette {
  textPrimary: string;
  textSecondary: string;
  borderSubtle: string;
  surface: string;
  gridLine: string;
  accent: string;
  accentSoft: string;
  danger: string;
  warn: string;
  success: string;
  segment: Record<SegmentKind, string>;
}

export function readChartPalette(): ChartPalette {
  return {
    textPrimary: cssVar("--text-primary", "#1b1f27"),
    textSecondary: cssVar("--text-secondary", "#5d6675"),
    borderSubtle: cssVar("--border-subtle", "rgba(0,0,0,0.08)"),
    surface: cssVar("--bg-surface", "#ffffff"),
    gridLine: cssVar("--chart-grid", "rgba(0,0,0,0.07)"),
    accent: cssVar("--accent", "#0f6cbd"),
    accentSoft: cssVar("--accent-soft", "rgba(15,108,189,0.14)"),
    danger: cssVar("--danger", "#c42b1c"),
    warn: cssVar("--warn", "#b86e00"),
    success: cssVar("--success", "#0f7b0f"),
    segment: {
      system: cssVar("--seg-system", "#6b7a90"),
      tools: cssVar("--seg-tools", "#8764b8"),
      user: cssVar("--seg-user", "#0f6cbd"),
      assistant: cssVar("--seg-assistant", "#0f7b0f"),
      thinking: cssVar("--seg-thinking", "#b86e00"),
      tool_call: cssVar("--seg-tool-call", "#c239b3"),
      tool_result: cssVar("--seg-tool-result", "#00838f"),
    },
  };
}

/** Shared tooltip shell class (styled with CSS variables in fluent.css). */
export const TOOLTIP_CLASS = "xray-tooltip";
