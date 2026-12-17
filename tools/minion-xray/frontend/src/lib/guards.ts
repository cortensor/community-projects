import type { CreateRunResponse, DiagnosisCause, DiagnosisAction, DiagnosisReport } from "../types/api";

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function isString(value: unknown): value is string {
  return typeof value === "string";
}

export function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function isBoolean(value: unknown): value is boolean {
  return typeof value === "boolean";
}

export function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString);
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

export function isDiagnosisReport(value: unknown): value is DiagnosisReport {
  if (!isRecord(value)) {
    return false;
  }
  return (
    isString(value.run_id) &&
    isNumber(value.health_score) &&
    isString(value.executive_summary) &&
    Array.isArray(value.root_causes) &&
    value.root_causes.every(isDiagnosisCause) &&
    Array.isArray(value.recommendations) &&
    value.recommendations.every(isDiagnosisAction) &&
    isString(value.cache_audit_summary) &&
    isString(value.tool_audit_summary) &&
    (value.openminion_session_id === null || isString(value.openminion_session_id)) &&
    (value.openminion_run_id === null || isString(value.openminion_run_id))
  );
}

export function isCreateRunResponse(value: unknown): value is CreateRunResponse {
  return isRecord(value) && isString(value.run_id) && isString(value.session_id);
}
