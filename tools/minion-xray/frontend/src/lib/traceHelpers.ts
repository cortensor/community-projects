import type {
  DiagnosisReport,
  LLMCallRecord,
  TraceRunSummary,
} from "../types/api";
import type { Theme } from "./format";
import { isDiagnosisReport, isRecord } from "./guards";

export type ToastKind = "info" | "success" | "error";

export interface ToastMessage {
  id: number;
  kind: ToastKind;
  text: string;
}

export const THEME_STORAGE_KEY = "minion-xray-theme";

export function readInitialTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "dark" || stored === "light") {
      return stored;
    }
  } catch {
    // Storage may be unavailable; fall back to the light Fluent theme.
  }
  return "light";
}

export function pickRunSummary(run: TraceRunSummary): TraceRunSummary {
  return {
    run_id: run.run_id,
    session_id: run.session_id,
    title: run.title,
    source: run.source,
    started_at: run.started_at,
    updated_at: run.updated_at,
    status: run.status,
    call_count: run.call_count,
    input_tokens: run.input_tokens,
    output_tokens: run.output_tokens,
    cached_input_tokens: run.cached_input_tokens,
    cache_hit_ratio: run.cache_hit_ratio,
    total_estimated_cost_usd: run.total_estimated_cost_usd,
    finding_count: run.finding_count,
    health_score: run.health_score,
    diagnosis_status: run.diagnosis_status,
  };
}

export interface CallTotals {
  call_count: number;
  input_tokens: number;
  output_tokens: number;
  cached_input_tokens: number;
  cache_hit_ratio: number;
  total_estimated_cost_usd: number;
}

export function computeCallTotals(calls: LLMCallRecord[]): CallTotals {
  let inputTokens = 0;
  let outputTokens = 0;
  let cachedTokens = 0;
  let cost = 0;
  for (const call of calls) {
    inputTokens += call.input_tokens;
    outputTokens += call.output_tokens;
    cachedTokens += call.cached_input_tokens;
    cost += call.estimated_cost_usd;
  }
  return {
    call_count: calls.length,
    input_tokens: inputTokens,
    output_tokens: outputTokens,
    cached_input_tokens: cachedTokens,
    cache_hit_ratio: inputTokens > 0 ? cachedTokens / inputTokens : 0,
    total_estimated_cost_usd: Number(cost.toFixed(6)),
  };
}

export function mergeCalls(
  existing: LLMCallRecord[],
  incoming: LLMCallRecord,
): LLMCallRecord[] {
  const map = new Map<string, LLMCallRecord>();
  for (const call of existing) {
    map.set(call.call_id, call);
  }
  map.set(incoming.call_id, incoming);
  return Array.from(map.values()).sort((a, b) => a.call_index - b.call_index);
}

export function extractDiagnosisReport(result: unknown): DiagnosisReport | null {
  if (isDiagnosisReport(result)) {
    return result;
  }
  if (isRecord(result)) {
    const keys = ["report", "diagnosis", "diagnosis_report", "latest_diagnosis"];
    for (const key of keys) {
      const candidate = result[key];
      if (isDiagnosisReport(candidate)) {
        return candidate;
      }
    }
  }
  return null;
}
