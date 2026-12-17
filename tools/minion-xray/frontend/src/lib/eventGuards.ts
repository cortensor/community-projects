import type {
  AnalyzerFindingsUpdatedPayload,
  ApprovalDecision,
  CacheBustDiff,
  ContextSegment,
  DiagnosisAction,
  DiagnosisCause,
  DiagnosisReport,
  DoctorFailedPayload,
  FindingCode,
  HealthFinding,
  LLMCallRecord,
  ProtocolKind,
  ProxyCallStartedPayload,
  SegmentKind,
  Severity,
  UsageSource,
  WorkbenchApprovalRequestedPayload,
  WorkbenchApprovalResolvedPayload,
  WorkbenchChunkKind,
  WorkbenchChunkPayload,
  WorkbenchCompletedPayload,
  WorkbenchTurnError,
  WSEvent,
} from "../types/api";
import { isNumber, isRecord, isString, isStringArray } from "./guards";

const PROTOCOLS: readonly ProtocolKind[] = [
  "openai_chat",
  "openai_responses",
  "anthropic_messages",
  "unknown",
];
const SEGMENT_KINDS: readonly SegmentKind[] = [
  "system",
  "tools",
  "user",
  "assistant",
  "thinking",
  "tool_call",
  "tool_result",
];
const SEVERITIES: readonly Severity[] = ["info", "warn", "critical"];
const FINDING_CODES: readonly FindingCode[] = [
  "BLOAT_TOOL_OUTPUT",
  "CACHE_BUST",
  "LOOP_THRASHING",
  "DEAD_WEIGHT_CONTEXT",
];
const USAGE_SOURCES: readonly UsageSource[] = ["provider", "estimated"];
const CHUNK_KINDS: readonly WorkbenchChunkKind[] = ["status", "approval", "final_text"];
const DECISIONS: readonly ApprovalDecision[] = ["allow_once", "deny"];

function isLiteral<T extends string>(value: unknown, options: readonly T[]): value is T {
  return typeof value === "string" && options.includes(value as T);
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isContextSegment(value: unknown): value is ContextSegment {
  return (
    isRecord(value) &&
    isLiteral(value.kind, SEGMENT_KINDS) &&
    isString(value.label) &&
    isNumber(value.chars) &&
    isNumber(value.estimated_tokens) &&
    isNumber(value.share_ratio) &&
    isString(value.content_hash) &&
    isString(value.preview)
  );
}

function isCacheBustDiff(value: unknown): value is CacheBustDiff {
  return (
    isRecord(value) &&
    isNumber(value.call_index) &&
    isNumber(value.prev_call_index) &&
    isNumber(value.prev_cache_hit_ratio) &&
    isNumber(value.curr_cache_hit_ratio) &&
    isNumber(value.lcp_char_offset) &&
    isString(value.divergence_section) &&
    isString(value.prev_snippet) &&
    isString(value.curr_snippet) &&
    isNumber(value.estimated_wasted_tokens)
  );
}

export function isLLMCallRecord(value: unknown): value is LLMCallRecord {
  return (
    isRecord(value) &&
    isString(value.call_id) &&
    isString(value.run_id) &&
    isNumber(value.call_index) &&
    isString(value.ts) &&
    isLiteral(value.protocol, PROTOCOLS) &&
    isString(value.model) &&
    isNumber(value.latency_ms) &&
    (value.ttft_ms === null || isNumber(value.ttft_ms)) &&
    isNumber(value.status_code) &&
    isNumber(value.input_tokens) &&
    isNumber(value.output_tokens) &&
    isNumber(value.cached_input_tokens) &&
    isNumber(value.cache_hit_ratio) &&
    isLiteral(value.usage_source, USAGE_SOURCES) &&
    isNumber(value.estimated_cost_usd) &&
    Array.isArray(value.segments) &&
    value.segments.every(isContextSegment) &&
    (value.cache_diff === null || isCacheBustDiff(value.cache_diff)) &&
    isStringArray(value.tool_calls)
  );
}

export function isHealthFinding(value: unknown): value is HealthFinding {
  return (
    isRecord(value) &&
    isString(value.finding_id) &&
    isString(value.run_id) &&
    isLiteral(value.code, FINDING_CODES) &&
    isLiteral(value.severity, SEVERITIES) &&
    isNumber(value.call_index) &&
    isString(value.title) &&
    isString(value.summary) &&
    isNumber(value.wasted_tokens) &&
    isRecord(value.evidence)
  );
}

function isDiagnosisCause(value: unknown): value is DiagnosisCause {
  return (
    isRecord(value) &&
    isString(value.category) &&
    isNumber(value.call_index) &&
    isString(value.explanation) &&
    isNumber(value.impact_tokens)
  );
}

function isDiagnosisAction(value: unknown): value is DiagnosisAction {
  return (
    isRecord(value) &&
    isNumber(value.priority) &&
    isString(value.title) &&
    isString(value.concrete_change) &&
    isNumber(value.expected_token_saving_pct)
  );
}

export function isDiagnosisReportPayload(value: unknown): value is DiagnosisReport {
  return (
    isRecord(value) &&
    isString(value.run_id) &&
    isNumber(value.health_score) &&
    isString(value.executive_summary) &&
    Array.isArray(value.root_causes) &&
    value.root_causes.every(isDiagnosisCause) &&
    Array.isArray(value.recommendations) &&
    value.recommendations.every(isDiagnosisAction) &&
    isString(value.cache_audit_summary) &&
    isString(value.tool_audit_summary) &&
    isNullableString(value.openminion_session_id) &&
    isNullableString(value.openminion_run_id)
  );
}

function isProxyCallStartedPayload(value: unknown): value is ProxyCallStartedPayload {
  return (
    isRecord(value) &&
    isString(value.call_id) &&
    isNumber(value.call_index) &&
    isString(value.model) &&
    isLiteral(value.protocol, PROTOCOLS)
  );
}

function isAnalyzerFindingsUpdatedPayload(value: unknown): value is AnalyzerFindingsUpdatedPayload {
  return isRecord(value) && Array.isArray(value.findings) && value.findings.every(isHealthFinding);
}

function isWorkbenchChunkPayload(value: unknown): value is WorkbenchChunkPayload {
  return (
    isRecord(value) &&
    isString(value.turn_id) &&
    isNumber(value.sequence) &&
    isLiteral(value.kind, CHUNK_KINDS) &&
    isRecord(value.data)
  );
}

function isApprovalRequestedPayload(value: unknown): value is WorkbenchApprovalRequestedPayload {
  return (
    isRecord(value) &&
    isString(value.approval_id) &&
    isString(value.turn_id) &&
    (value.source === "workbench" || value.source === "doctor") &&
    isString(value.tool_name) &&
    isRecord(value.args) &&
    isString(value.risk_summary)
  );
}

function isApprovalResolvedPayload(value: unknown): value is WorkbenchApprovalResolvedPayload {
  return (
    isRecord(value) &&
    isString(value.approval_id) &&
    isLiteral(value.decision, DECISIONS)
  );
}

function isTurnError(value: unknown): value is WorkbenchTurnError {
  return typeof value === "string" || isRecord(value);
}

function isWorkbenchCompletedPayload(value: unknown): value is WorkbenchCompletedPayload {
  return (
    isRecord(value) &&
    isString(value.turn_id) &&
    isString(value.session_id) &&
    isString(value.thread_id) &&
    isString(value.final_text) &&
    Array.isArray(value.errors) &&
    value.errors.every(isTurnError)
  );
}

function isDoctorFailedPayload(value: unknown): value is DoctorFailedPayload {
  return isRecord(value) && isString(value.error_code) && isString(value.message);
}

/** Runtime guard for raw WebSocket frames; anything malformed is discarded safely. */
export function parseWSEvent(raw: unknown): WSEvent | null {
  if (
    !isRecord(raw) ||
    !isString(raw.type) ||
    !isString(raw.ts) ||
    !isString(raw.run_id) ||
    !("payload" in raw)
  ) {
    return null;
  }
  const base = { ts: raw.ts, run_id: raw.run_id };
  const payload: unknown = raw.payload;
  switch (raw.type) {
    case "proxy.call_started":
      return isProxyCallStartedPayload(payload)
        ? { ...base, type: "proxy.call_started", payload }
        : null;
    case "proxy.call_completed":
      return isLLMCallRecord(payload)
        ? { ...base, type: "proxy.call_completed", payload }
        : null;
    case "analyzer.findings_updated":
      return isAnalyzerFindingsUpdatedPayload(payload)
        ? { ...base, type: "analyzer.findings_updated", payload }
        : null;
    case "workbench.chunk":
      return isWorkbenchChunkPayload(payload)
        ? { ...base, type: "workbench.chunk", payload }
        : null;
    case "workbench.approval_requested":
      return isApprovalRequestedPayload(payload)
        ? { ...base, type: "workbench.approval_requested", payload }
        : null;
    case "workbench.approval_resolved":
      return isApprovalResolvedPayload(payload)
        ? { ...base, type: "workbench.approval_resolved", payload }
        : null;
    case "workbench.completed":
      return isWorkbenchCompletedPayload(payload)
        ? { ...base, type: "workbench.completed", payload }
        : null;
    case "doctor.completed":
      return isDiagnosisReportPayload(payload)
        ? { ...base, type: "doctor.completed", payload }
        : null;
    case "doctor.failed":
      return isDoctorFailedPayload(payload)
        ? { ...base, type: "doctor.failed", payload }
        : null;
    default:
      return null;
  }
}
