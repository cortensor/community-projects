export interface RiskFinding {
  severity: "HIGH" | "MEDIUM" | "LOW";
  file_path: string;
  category: string;
  evidence: string;
  recommendation: string;
}

export interface TriageReport {
  decision: "APPROVE" | "CHANGES_REQUESTED" | "BLOCK";
  risk_score: number;
  summary: string;
  findings: RiskFinding[];
  required_checks: string[];
}

export interface StageTrace {
  stage: string;
  building_blocks: string[];
  status: "ok" | "blocked_as_expected" | "error";
  duration_ms: number;
  session_id?: string | null;
  run_id?: string | null;
  output_preview: string;
  details?: Record<string, unknown>;
}

export interface ToolInvocation {
  tool: string;
  args: Record<string, unknown>;
  summary: string;
}

export interface WorkflowArtifact {
  project: string;
  version: string;
  openminion_version: string;
  provider_label: string;
  model_label: string;
  target_repo: string;
  generated_at: string;
  capability_matrix: Record<string, unknown>[];
  tool_invocations: ToolInvocation[];
  triage_report: TriageReport | null;
  stages: StageTrace[];
  remediation_plan: string;
  executive_summary: string;
}
