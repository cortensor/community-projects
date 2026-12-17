import type {
  ContextSegment,
  FindingCode,
  PermissionMode,
  ProtocolKind,
  SegmentKind,
  Severity,
  WorkbenchTurnError,
} from "../types/api";

export type Theme = "light" | "dark";

export const SEGMENT_KINDS: readonly SegmentKind[] = [
  "system",
  "tools",
  "user",
  "assistant",
  "thinking",
  "tool_call",
  "tool_result",
];

export const SEGMENT_LABELS: Record<SegmentKind, string> = {
  system: "System Prompt",
  tools: "Tool Definitions",
  user: "User Message",
  assistant: "Assistant Reply",
  thinking: "Reasoning",
  tool_call: "Tool Call",
  tool_result: "Tool Result",
};

export const SEVERITY_LABELS: Record<Severity, string> = {
  info: "Info",
  warn: "Warning",
  critical: "Critical",
};

export const FINDING_LABELS: Record<FindingCode, string> = {
  BLOAT_TOOL_OUTPUT: "Tool Output Bloat",
  CACHE_BUST: "Prompt Cache Bust",
  LOOP_THRASHING: "Tool Call Loop",
  DEAD_WEIGHT_CONTEXT: "Dead-Weight Context",
};

export const PROTOCOL_LABELS: Record<ProtocolKind, string> = {
  openai_chat: "OpenAI Chat",
  openai_responses: "OpenAI Responses",
  anthropic_messages: "Anthropic Messages",
  unknown: "Unknown",
};

export const PERMISSION_LABELS: Record<PermissionMode, string> = {
  ask: "Ask Every Time",
  read_only: "Read-Only",
  workspace_auto: "Workspace Auto",
};

export const SEVERITY_RANK: Record<Severity, number> = {
  critical: 0,
  warn: 1,
  info: 2,
};

const numberFormatter = new Intl.NumberFormat("en-US");
const percentFormatterCache = new Map<number, Intl.NumberFormat>();

const compactFormatter = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatTokens(value: number): string {
  return numberFormatter.format(Math.round(value));
}

export function formatCompactTokens(value: number): string {
  return compactFormatter.format(value);
}

export function healthTone(score: number | null): "good" | "warn" | "bad" | "none" {
  if (score === null) {
    return "none";
  }
  if (score >= 80) {
    return "good";
  }
  if (score >= 60) {
    return "warn";
  }
  return "bad";
}

export function formatPercent(ratio: number, maxFractionDigits = 1): string {
  const clamped = Number.isFinite(ratio) ? Math.min(1, Math.max(0, ratio)) : 0;
  let formatter = percentFormatterCache.get(maxFractionDigits);
  if (!formatter) {
    formatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: maxFractionDigits });
    percentFormatterCache.set(maxFractionDigits, formatter);
  }
  return `${formatter.format(clamped * 100)}%`;
}

export function formatPctValue(value: number, maxFractionDigits = 0): string {
  const safe = Number.isFinite(value) ? value : 0;
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: maxFractionDigits }).format(safe)}%`;
}

export function formatUsd(cost: number): string {
  if (!Number.isFinite(cost) || cost <= 0) {
    return "$0.0000";
  }
  return cost >= 1 ? `$${cost.toFixed(2)}` : `$${cost.toFixed(4)}`;
}

export function formatMs(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms)) {
    return "—";
  }
  if (ms >= 1000) {
    return `${(ms / 1000).toFixed(2)} s`;
  }
  return `${Math.round(ms)} ms`;
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

export function formatClock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

export function truncateMiddle(value: string, maxLength = 22): string {
  if (value.length <= maxLength) {
    return value;
  }
  const head = Math.ceil((maxLength - 3) / 2);
  const tail = Math.floor((maxLength - 3) / 2);
  return `${value.slice(0, head)}...${value.slice(value.length - tail)}`;
}

export function truncate(value: string, maxLength = 180): string {
  if (value.length <= maxLength) {
    return value;
  }
  return `${value.slice(0, maxLength - 3)}...`;
}

export function formatJson(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  try {
    const serialized = JSON.stringify(value, null, 2);
    return serialized === undefined ? String(value) : serialized;
  } catch {
    return String(value);
  }
}

export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const CHUNK_TEXT_KEYS = [
  "message",
  "text",
  "delta",
  "detail",
  "status",
  "phase",
  "label",
  "summary",
  "content",
  "step",
  "tool_name",
  "name",
  "error",
  "reason",
] as const;

/** Pull a human-readable status line out of an opaque `workbench.chunk.data` object. */
export function extractChunkText(data: Record<string, unknown>): string {
  for (const key of CHUNK_TEXT_KEYS) {
    const value = data[key];
    if (typeof value === "string" && value.trim().length > 0) {
      return truncate(value.trim(), 400);
    }
  }
  const serialized = formatJson(data);
  return truncate(serialized.replace(/\s+/g, " "), 240);
}

export function normalizeTurnErrors(errors: WorkbenchTurnError[]): string[] {
  const result: string[] = [];
  for (const item of errors) {
    if (typeof item === "string") {
      if (item.trim().length > 0) {
        result.push(item.trim());
      }
      continue;
    }
    const code = typeof item.code === "string" ? item.code : "";
    const message = typeof item.message === "string" ? item.message : "";
    if (code && message) {
      result.push(`${code}: ${message}`);
    } else if (message) {
      result.push(message);
    } else if (code) {
      result.push(code);
    } else {
      result.push(formatJson(item));
    }
  }
  return result;
}

export function largestSegment(segments: ContextSegment[]): ContextSegment | null {
  let best: ContextSegment | null = null;
  for (const segment of segments) {
    if (!best || segment.estimated_tokens > best.estimated_tokens) {
      best = segment;
    }
  }
  return best;
}

export function collectToolLabels(segments: ContextSegment[], toolCalls: string[]): string[] {
  const labels = new Set<string>();
  for (const name of toolCalls) {
    if (name.trim().length > 0) {
      labels.add(name.trim());
    }
  }
  for (const segment of segments) {
    if (segment.kind === "tool_call" || segment.kind === "tool_result" || segment.kind === "tools") {
      const label = segment.label.trim();
      if (label.length > 0 && label !== "tool_definitions") {
        labels.add(label);
      }
    }
  }
  return Array.from(labels).slice(0, 4);
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }
  return "Unknown error";
}
