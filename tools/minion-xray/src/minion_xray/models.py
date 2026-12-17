"""Single source of truth for all Minion X-Ray data contracts.

All cross-module and frontend/backend payloads use ``snake_case`` field names
defined here. Keep this file within 350 lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

ProviderPresetId = Literal[
    "deepseek", "openai", "anthropic", "opencode_go", "groq", "ollama", "cortensor", "custom"
]
ProtocolKind = Literal["openai_chat", "openai_responses", "anthropic_messages", "unknown"]
SegmentKind = Literal[
    "system", "tools", "user", "assistant", "thinking", "tool_call", "tool_result"
]
Severity = Literal["info", "warn", "critical"]
FindingCode = Literal["BLOAT_TOOL_OUTPUT", "CACHE_BUST", "LOOP_THRASHING", "DEAD_WEIGHT_CONTEXT"]
PermissionMode = Literal["ask", "read_only", "workspace_auto"]
ApprovalDecision = Literal["allow_once", "deny"]


class WSEventType(StrEnum):
    PROXY_CALL_STARTED = "proxy.call_started"
    PROXY_CALL_COMPLETED = "proxy.call_completed"
    ANALYZER_FINDINGS_UPDATED = "analyzer.findings_updated"
    WORKBENCH_CHUNK = "workbench.chunk"
    WORKBENCH_APPROVAL_REQUESTED = "workbench.approval_requested"
    WORKBENCH_APPROVAL_RESOLVED = "workbench.approval_resolved"
    WORKBENCH_COMPLETED = "workbench.completed"
    DOCTOR_COMPLETED = "doctor.completed"
    DOCTOR_FAILED = "doctor.failed"


class ProviderPresetInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    preset: ProviderPresetId
    label: str
    upstream_base_url: str
    default_model: str
    openminion_provider: str
    api_key_env: str


PROVIDER_PRESETS: dict[ProviderPresetId, ProviderPresetInfo] = {
    "deepseek": ProviderPresetInfo(
        preset="deepseek",
        label="DeepSeek",
        upstream_base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        openminion_provider="openai",
        api_key_env="DEEPSEEK_API_KEY",
    ),
    "openai": ProviderPresetInfo(
        preset="openai",
        label="OpenAI",
        upstream_base_url="https://api.openai.com/v1",
        default_model="gpt-4.1-mini",
        openminion_provider="openai",
        api_key_env="OPENAI_API_KEY",
    ),
    "anthropic": ProviderPresetInfo(
        preset="anthropic",
        label="Anthropic",
        upstream_base_url="https://api.anthropic.com/v1",
        default_model="claude-sonnet-5",
        openminion_provider="anthropic",
        api_key_env="ANTHROPIC_API_KEY",
    ),
    "opencode_go": ProviderPresetInfo(
        preset="opencode_go",
        label="OpenCode Go",
        upstream_base_url="https://opencode.ai/inference/go/openai/v1",
        default_model="deepseek-v4.1-flash",
        openminion_provider="openai",
        api_key_env="OPENCODE_API_KEY",
    ),
    "groq": ProviderPresetInfo(
        preset="groq",
        label="Groq",
        upstream_base_url="https://api.groq.com/openai/v1",
        default_model="llama-3.3-70b-versatile",
        openminion_provider="groq",
        api_key_env="GROQ_API_KEY",
    ),
    "ollama": ProviderPresetInfo(
        preset="ollama",
        label="Ollama",
        upstream_base_url="http://127.0.0.1:11434",
        default_model="llama3.1",
        openminion_provider="ollama",
        api_key_env="OLLAMA_API_KEY",
    ),
    "cortensor": ProviderPresetInfo(
        preset="cortensor",
        label="Cortensor",
        upstream_base_url="http://127.0.0.1:8080/api/v2/completions",
        default_model="gpt-oss-20b",
        openminion_provider="cortensor",
        api_key_env="CORTENSOR_API_KEY",
    ),
    "custom": ProviderPresetInfo(
        preset="custom",
        label="Custom (OpenAI-compatible)",
        upstream_base_url="https://api.openai.com/v1",
        default_model="gpt-4.1-mini",
        openminion_provider="openai",
        api_key_env="CUSTOM_API_KEY",
    ),
}


@dataclass(frozen=True, slots=True)
class ModelPricing:
    input_per_1m_usd: float
    output_per_1m_usd: float
    cached_input_per_1m_usd: float


MODEL_PRICING_PER_1M: dict[str, ModelPricing] = {
    "deepseek-chat": ModelPricing(0.27, 1.10, 0.07),
    "deepseek-reasoner": ModelPricing(0.55, 2.19, 0.14),
    "gpt-4.1-mini": ModelPricing(0.40, 1.60, 0.10),
    "gpt-4.1": ModelPricing(2.00, 8.00, 0.50),
    "gpt-4o-mini": ModelPricing(0.15, 0.60, 0.075),
    "claude-sonnet-5": ModelPricing(3.00, 15.00, 0.30),
    "deepseek-v4.1-flash": ModelPricing(0.15, 0.60, 0.003),
    "deepseek-v4-pro": ModelPricing(0.66, 1.98, 0.022),
    "glm-5.3": ModelPricing(1.40, 4.40, 0.26),
    "glm-5.3-flash": ModelPricing(0.15, 0.50, 0.03),
    "kimi-k3": ModelPricing(3.00, 15.00, 0.30),
    "kimi-k3.1-pro": ModelPricing(2.00, 10.00, 0.20),
    "llama-3.3-70b-versatile": ModelPricing(0.59, 0.79, 0.0),
    "llama3.1": ModelPricing(0.0, 0.0, 0.0),
    "gpt-oss-20b": ModelPricing(0.0, 0.0, 0.0),
}


class ProviderSettings(BaseModel):
    preset: ProviderPresetId
    model: str = Field(min_length=1)
    upstream_base_url: str = Field(min_length=1)
    api_key: str = ""
    custom_label: str = Field(default="", max_length=64)
    workspace_dir: str = Field(min_length=1)
    permission_mode: PermissionMode = "ask"

    @field_validator("model", "upstream_base_url", "workspace_dir", "custom_label", mode="before")
    @classmethod
    def _clean_text(cls, value: object, info: ValidationInfo) -> object:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if info.field_name != "custom_label" and not cleaned:
            raise ValueError(f"{info.field_name} must not be blank")
        if info.field_name == "upstream_base_url" and not cleaned.lower().startswith(
            ("http://", "https://")
        ):
            raise ValueError("upstream_base_url must start with http:// or https://")
        return cleaned


class ProviderSettingsView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: ProviderPresetId
    model: str
    upstream_base_url: str
    api_key_masked: str
    has_api_key: bool
    workspace_dir: str
    permission_mode: PermissionMode = "ask"


class PresetProfileView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: ProviderPresetId
    model: str
    upstream_base_url: str
    custom_label: str = ""
    api_key_masked: str = ""
    has_api_key: bool = False


class ContextSegment(BaseModel):
    kind: SegmentKind
    label: str
    chars: int = Field(ge=0)
    estimated_tokens: int = Field(ge=0)
    share_ratio: float = Field(ge=0.0, le=1.0)
    content_hash: str
    preview: str = Field(max_length=200)


class CacheBustDiff(BaseModel):
    call_index: int = Field(ge=1)
    prev_call_index: int = Field(ge=1)
    prev_cache_hit_ratio: float = Field(ge=0.0, le=1.0)
    curr_cache_hit_ratio: float = Field(ge=0.0, le=1.0)
    lcp_char_offset: int = Field(ge=0)
    divergence_section: str
    prev_snippet: str = Field(max_length=240)
    curr_snippet: str = Field(max_length=240)
    estimated_wasted_tokens: int = Field(ge=0)


class LLMCallRecord(BaseModel):
    call_id: str
    run_id: str
    call_index: int = Field(ge=1)
    ts: str
    protocol: ProtocolKind
    model: str
    latency_ms: int = Field(ge=0)
    ttft_ms: int | None = Field(default=None, ge=0)
    status_code: int
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(ge=0)
    cache_hit_ratio: float = Field(ge=0.0, le=1.0)
    usage_source: Literal["provider", "estimated"]
    estimated_cost_usd: float = Field(ge=0.0)
    segments: list[ContextSegment] = Field(default_factory=list)
    cache_diff: CacheBustDiff | None = None
    tool_calls: list[str] = Field(default_factory=list)


class HealthFinding(BaseModel):
    finding_id: str
    run_id: str
    code: FindingCode
    severity: Severity
    call_index: int = Field(ge=1)
    title: str
    summary: str
    wasted_tokens: int = Field(ge=0)
    evidence: dict[str, object] = Field(default_factory=dict)


class DiagnosisCause(BaseModel):
    category: str
    call_index: int
    explanation: str
    impact_tokens: int = Field(ge=0)


class DiagnosisAction(BaseModel):
    priority: int = Field(ge=1, le=5)
    title: str
    concrete_change: str
    expected_token_saving_pct: float = Field(ge=0.0, le=100.0)


class DiagnosisReport(BaseModel):
    run_id: str
    health_score: int = Field(ge=0, le=100)
    executive_summary: str
    root_causes: list[DiagnosisCause] = Field(default_factory=list)
    recommendations: list[DiagnosisAction] = Field(default_factory=list)
    cache_audit_summary: str = ""
    tool_audit_summary: str = ""
    openminion_session_id: str | None = None
    openminion_run_id: str | None = None


class TraceRunSummary(BaseModel):
    run_id: str
    session_id: str
    title: str
    source: Literal["live", "demo"]
    started_at: str
    updated_at: str
    status: Literal["active", "completed", "failed"] = "active"
    call_count: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    cache_hit_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    total_estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    finding_count: int = Field(default=0, ge=0)
    health_score: int | None = Field(default=None, ge=0, le=100)
    diagnosis_status: Literal["none", "running", "completed", "failed"] = "none"


class TraceRunDetail(TraceRunSummary):
    calls: list[LLMCallRecord] = Field(default_factory=list)
    findings: list[HealthFinding] = Field(default_factory=list)
    latest_diagnosis: DiagnosisReport | None = None


class WorkbenchTurnRequest(BaseModel):
    message: str = Field(min_length=1)
    run_id: str | None = None
    session_id: str | None = None
    thread_id: str | None = None
    resume: bool = False
    permission_mode: PermissionMode = "ask"
    agent_id: str | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecision


class DiagnoseRequest(BaseModel):
    export_patch: bool = False


class CreateRunRequest(BaseModel):
    title: str = Field(default="New Session", min_length=1)
    session_id: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    openminion_version: str
    proxy_port: int = Field(ge=0)


class SettingsResponse(BaseModel):
    settings: ProviderSettingsView
    presets: list[ProviderPresetInfo]
    preset_profiles: dict[ProviderPresetId, PresetProfileView] = Field(default_factory=dict)


class WorkbenchTurnResponse(BaseModel):
    turn_id: str
    run_id: str
    session_id: str
    status: Literal["accepted", "running"] = "accepted"


class WSEvent(BaseModel):
    type: WSEventType
    ts: str
    run_id: str
    payload: dict[str, object] = Field(default_factory=dict)
