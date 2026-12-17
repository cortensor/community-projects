/**
 * Frontend contract mirror of `src/minion_xray/models.py` (single source of truth).
 * All field names and enum values stay 100% snake_case and verbatim — never camelCase.
 */

export type ProviderPresetId =
  | "deepseek"
  | "openai"
  | "anthropic"
  | "opencode_go"
  | "groq"
  | "ollama"
  | "cortensor"
  | "custom";

export type ProtocolKind = "openai_chat" | "openai_responses" | "anthropic_messages" | "unknown";

export type SegmentKind =
  | "system"
  | "tools"
  | "user"
  | "assistant"
  | "thinking"
  | "tool_call"
  | "tool_result";

export type Severity = "info" | "warn" | "critical";

export type FindingCode =
  | "BLOAT_TOOL_OUTPUT"
  | "CACHE_BUST"
  | "LOOP_THRASHING"
  | "DEAD_WEIGHT_CONTEXT";

export type PermissionMode = "ask" | "read_only" | "workspace_auto";

export type ApprovalDecision = "allow_once" | "deny";

export type UsageSource = "provider" | "estimated";

export const WS_EVENT_TYPES = [
  "proxy.call_started",
  "proxy.call_completed",
  "analyzer.findings_updated",
  "workbench.chunk",
  "workbench.approval_requested",
  "workbench.approval_resolved",
  "workbench.completed",
  "doctor.completed",
  "doctor.failed",
] as const;

export type WSEventType = (typeof WS_EVENT_TYPES)[number];

export interface ProviderPresetInfo {
  preset: ProviderPresetId;
  label: string;
  upstream_base_url: string;
  default_model: string;
  openminion_provider: string;
  api_key_env: string;
}

export interface ProviderSettings {
  preset: ProviderPresetId;
  model: string;
  upstream_base_url: string;
  api_key: string;
  workspace_dir: string;
  permission_mode: PermissionMode;
  custom_label?: string;
}

export interface ProviderSettingsView {
  preset: ProviderPresetId;
  model: string;
  upstream_base_url: string;
  api_key_masked: string;
  has_api_key: boolean;
  workspace_dir: string;
  permission_mode: PermissionMode;
}

export interface PresetProfileView {
  preset: ProviderPresetId;
  model: string;
  upstream_base_url: string;
  custom_label: string;
  api_key_masked: string;
  has_api_key: boolean;
}

export interface ContextSegment {
  kind: SegmentKind;
  label: string;
  chars: number;
  estimated_tokens: number;
  share_ratio: number;
  content_hash: string;
  preview: string;
}

export interface CacheBustDiff {
  call_index: number;
  prev_call_index: number;
  prev_cache_hit_ratio: number;
  curr_cache_hit_ratio: number;
  lcp_char_offset: number;
  divergence_section: string;
  prev_snippet: string;
  curr_snippet: string;
  estimated_wasted_tokens: number;
}

export interface LLMCallRecord {
  call_id: string;
  run_id: string;
  call_index: number;
  ts: string;
  protocol: ProtocolKind;
  model: string;
  latency_ms: number;
  ttft_ms: number | null;
  status_code: number;
  input_tokens: number;
  output_tokens: number;
  cached_input_tokens: number;
  cache_hit_ratio: number;
  usage_source: UsageSource;
  estimated_cost_usd: number;
  segments: ContextSegment[];
  cache_diff: CacheBustDiff | null;
  tool_calls: string[];
}

export interface HealthFinding {
  finding_id: string;
  run_id: string;
  code: FindingCode;
  severity: Severity;
  call_index: number;
  title: string;
  summary: string;
  wasted_tokens: number;
  evidence: Record<string, unknown>;
}

export interface DiagnosisCause {
  category: string;
  call_index: number;
  explanation: string;
  impact_tokens: number;
}

export interface DiagnosisAction {
  priority: number;
  title: string;
  concrete_change: string;
  expected_token_saving_pct: number;
}

export interface DiagnosisReport {
  run_id: string;
  health_score: number;
  executive_summary: string;
  root_causes: DiagnosisCause[];
  recommendations: DiagnosisAction[];
  cache_audit_summary: string;
  tool_audit_summary: string;
  openminion_session_id: string | null;
  openminion_run_id: string | null;
}

export interface TraceRunSummary {
  run_id: string;
  session_id: string;
  title: string;
  source: "live" | "demo";
  started_at: string;
  updated_at: string;
  status: "active" | "completed" | "failed";
  call_count: number;
  input_tokens: number;
  output_tokens: number;
  cached_input_tokens: number;
  cache_hit_ratio: number;
  total_estimated_cost_usd: number;
  finding_count: number;
  health_score: number | null;
  diagnosis_status: "none" | "running" | "completed" | "failed";
}

export interface TraceRunDetail extends TraceRunSummary {
  calls: LLMCallRecord[];
  findings: HealthFinding[];
  latest_diagnosis: DiagnosisReport | null;
}

export interface WorkbenchTurnRequest {
  message: string;
  run_id: string | null;
  session_id: string | null;
  thread_id: string | null;
  resume: boolean;
  permission_mode: PermissionMode;
  agent_id: string | null;
}

export interface WorkbenchTurnResponse {
  turn_id: string;
  run_id: string;
  session_id: string;
  status: "accepted" | "running";
}

export interface ApprovalDecisionRequest {
  decision: ApprovalDecision;
}

export interface DiagnoseRequest {
  export_patch: boolean;
}

export interface CreateRunRequest {
  title: string;
  session_id: string | null;
}

export interface HealthResponse {
  status: "ok";
  version: string;
  openminion_version: string;
  proxy_port: number;
}

export interface SettingsResponse {
  settings: ProviderSettingsView;
  presets: ProviderPresetInfo[];
  preset_profiles?: Partial<Record<ProviderPresetId, PresetProfileView>>;
}

/* -------------------------------------------------------------------------- */
/* WebSocket events (`/ws/events`)                                            */
/* -------------------------------------------------------------------------- */

export interface ProxyCallStartedPayload {
  call_id: string;
  call_index: number;
  model: string;
  protocol: ProtocolKind;
}

export type ProxyCallCompletedPayload = LLMCallRecord;

export interface AnalyzerFindingsUpdatedPayload {
  findings: HealthFinding[];
}

export type WorkbenchChunkKind = "status" | "approval" | "final_text";

export interface WorkbenchChunkPayload {
  turn_id: string;
  sequence: number;
  kind: WorkbenchChunkKind;
  data: Record<string, unknown>;
}

export type ApprovalSource = "workbench" | "doctor";

export interface WorkbenchApprovalRequestedPayload {
  approval_id: string;
  turn_id: string;
  source: ApprovalSource;
  tool_name: string;
  args: Record<string, unknown>;
  risk_summary: string;
}

export interface WorkbenchApprovalResolvedPayload {
  approval_id: string;
  decision: ApprovalDecision;
}

export interface WorkbenchTurnErrorObject {
  code?: string;
  message?: string;
  [key: string]: unknown;
}

export type WorkbenchTurnError = string | WorkbenchTurnErrorObject;

export interface WorkbenchCompletedPayload {
  turn_id: string;
  session_id: string;
  thread_id: string;
  final_text: string;
  errors: WorkbenchTurnError[];
}

export type DoctorCompletedPayload = DiagnosisReport;

export interface DoctorFailedPayload {
  error_code: string;
  message: string;
}

interface WSEventEnvelope<TType extends WSEventType, TPayload> {
  type: TType;
  ts: string;
  run_id: string;
  payload: TPayload;
}

export type ProxyCallStartedEvent = WSEventEnvelope<
  "proxy.call_started",
  ProxyCallStartedPayload
>;
export type ProxyCallCompletedEvent = WSEventEnvelope<
  "proxy.call_completed",
  ProxyCallCompletedPayload
>;
export type AnalyzerFindingsUpdatedEvent = WSEventEnvelope<
  "analyzer.findings_updated",
  AnalyzerFindingsUpdatedPayload
>;
export type WorkbenchChunkEvent = WSEventEnvelope<"workbench.chunk", WorkbenchChunkPayload>;
export type WorkbenchApprovalRequestedEvent = WSEventEnvelope<
  "workbench.approval_requested",
  WorkbenchApprovalRequestedPayload
>;
export type WorkbenchApprovalResolvedEvent = WSEventEnvelope<
  "workbench.approval_resolved",
  WorkbenchApprovalResolvedPayload
>;
export type WorkbenchCompletedEvent = WSEventEnvelope<
  "workbench.completed",
  WorkbenchCompletedPayload
>;
export type DoctorCompletedEvent = WSEventEnvelope<"doctor.completed", DoctorCompletedPayload>;
export type DoctorFailedEvent = WSEventEnvelope<"doctor.failed", DoctorFailedPayload>;

export type WSEvent =
  | ProxyCallStartedEvent
  | ProxyCallCompletedEvent
  | AnalyzerFindingsUpdatedEvent
  | WorkbenchChunkEvent
  | WorkbenchApprovalRequestedEvent
  | WorkbenchApprovalResolvedEvent
  | WorkbenchCompletedEvent
  | DoctorCompletedEvent
  | DoctorFailedEvent;

/* -------------------------------------------------------------------------- */
/* Additional REST response shapes not declared as Pydantic models            */
/* -------------------------------------------------------------------------- */

/** `POST /api/runs` returns the created run id and its session id. */
export interface CreateRunResponse {
  run_id: string;
  session_id: string;
}

/** `GET /api/openminion/diagnostics` — managed runtime posture & tool inventory. */
export interface OpenMinionDiagnosticsResponse {
  runtime_posture?: unknown;
  tool_inventory_report?: unknown;
  [key: string]: unknown;
}
