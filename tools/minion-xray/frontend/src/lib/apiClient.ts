import type {
  ApprovalDecision,
  ApprovalDecisionRequest,
  CreateRunRequest,
  CreateRunResponse,
  DiagnoseRequest,
  HealthResponse,
  OpenMinionDiagnosticsResponse,
  ProviderSettings,
  SettingsResponse,
  TraceRunDetail,
  TraceRunSummary,
  WorkbenchTurnRequest,
  WorkbenchTurnResponse,
} from "../types/api";
import { isCreateRunResponse, isRecord } from "./guards";

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function formatDetailItem(item: unknown): string {
  if (typeof item === "string") {
    return item;
  }
  if (isRecord(item)) {
    const msg = typeof item.msg === "string" ? item.msg : "";
    const loc = Array.isArray(item.loc)
      ? item.loc.filter((part): part is string | number => typeof part === "string" || typeof part === "number").join(".")
      : "";
    if (msg && loc) {
      return `${loc}: ${msg}`;
    }
    if (msg) {
      return msg;
    }
  }
  return "";
}

function extractErrorMessage(body: unknown, fallback: string): string {
  if (typeof body === "string") {
    const trimmed = body.trim();
    if (trimmed.length > 0) {
      return trimmed.length > 400 ? `${trimmed.slice(0, 397)}...` : trimmed;
    }
    return fallback;
  }
  if (isRecord(body)) {
    const detail = body.detail ?? body.message ?? body.error;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail.trim();
    }
    if (Array.isArray(detail)) {
      const parts = detail.map(formatDetailItem).filter((part) => part.length > 0);
      if (parts.length > 0) {
        return parts.join("; ");
      }
    }
    if (isRecord(detail)) {
      const nested = detail.message ?? detail.error ?? detail.detail;
      if (typeof nested === "string" && nested.trim().length > 0) {
        return nested.trim();
      }
    }
    if (typeof body.message === "string" && body.message.trim().length > 0) {
      return body.message.trim();
    }
  }
  return fallback;
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init?.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (init?.headers) {
    const extra = new Headers(init.headers);
    extra.forEach((value, key) => {
      headers[key] = value;
    });
  }

  let response: Response;
  try {
    response = await fetch(path, { ...init, headers });
  } catch (error: unknown) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new ApiError(`Unable to reach Minion X-Ray service: ${reason}`, 0);
  }

  let raw = "";
  try {
    raw = await response.text();
  } catch {
    raw = "";
  }

  let parsed: unknown = null;
  if (raw.length > 0) {
    try {
      parsed = JSON.parse(raw) as unknown;
    } catch {
      parsed = raw;
    }
  }

  if (!response.ok) {
    const fallback =
      response.status === 0
        ? "Request failed: network unavailable"
        : `Request failed (HTTP ${response.status} ${response.statusText})`.trim();
    throw new ApiError(extractErrorMessage(parsed, fallback), response.status);
  }

  return parsed;
}

export async function getHealth(): Promise<HealthResponse> {
  return (await request("/api/health")) as HealthResponse;
}

export async function getSettings(): Promise<SettingsResponse> {
  return (await request("/api/settings")) as SettingsResponse;
}

export async function updateSettings(settings: ProviderSettings): Promise<SettingsResponse> {
  return (await request("/api/settings", {
    method: "PUT",
    body: JSON.stringify(settings),
  })) as SettingsResponse;
}

export async function listRuns(): Promise<TraceRunSummary[]> {
  const data = await request("/api/runs");
  return Array.isArray(data) ? (data as TraceRunSummary[]) : [];
}

export async function createRun(payload: CreateRunRequest): Promise<CreateRunResponse> {
  const data = await request("/api/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!isCreateRunResponse(data)) {
    throw new ApiError("Invalid create-run response format", 200);
  }
  return data;
}

export async function getRunDetail(runId: string): Promise<TraceRunDetail> {
  return (await request(`/api/runs/${encodeURIComponent(runId)}`)) as TraceRunDetail;
}

export async function deleteRun(runId: string): Promise<void> {
  await request(`/api/runs/${encodeURIComponent(runId)}`, { method: "DELETE" });
}

export async function loadDemoTraces(): Promise<unknown> {
  return request("/api/demo/load", { method: "POST" });
}

export async function submitWorkbenchTurn(
  payload: WorkbenchTurnRequest,
): Promise<WorkbenchTurnResponse> {
  return (await request("/api/workbench/turn", {
    method: "POST",
    body: JSON.stringify(payload),
  })) as WorkbenchTurnResponse;
}

export async function resolveApproval(
  approvalId: string,
  decision: ApprovalDecision,
): Promise<void> {
  const body: ApprovalDecisionRequest = { decision };
  await request(`/api/workbench/approvals/${encodeURIComponent(approvalId)}`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function cancelWorkbenchTurn(turnId: string): Promise<void> {
  await request(`/api/workbench/cancel/${encodeURIComponent(turnId)}`, { method: "POST" });
}

export async function runDiagnosis(runId: string, exportPatch: boolean): Promise<unknown> {
  const body: DiagnoseRequest = { export_patch: exportPatch };
  return request(`/api/diagnose/${encodeURIComponent(runId)}`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getOpenMinionDiagnostics(): Promise<OpenMinionDiagnosticsResponse> {
  const data = await request("/api/openminion/diagnostics");
  return isRecord(data) ? data : {};
}

export const apiClient = {
  getHealth,
  getSettings,
  updateSettings,
  listRuns,
  createRun,
  getRunDetail,
  deleteRun,
  loadDemoTraces,
  submitWorkbenchTurn,
  resolveApproval,
  cancelWorkbenchTurn,
  runDiagnosis,
  getOpenMinionDiagnostics,
};
