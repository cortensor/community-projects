"""Frozen data model (design.md §6, §6.1). Field names are part of the --from contract."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["bug", "docs", "feature", "question", "security", "spam"]
Decision = Literal["allow", "deny"]


class Issue(BaseModel):
    id: str
    title: str
    body: str
    author: str
    created_at: str


class SecretHit(BaseModel):
    pattern_id: str
    field: Literal["title", "body"]


class ModelTriage(BaseModel):
    """What the model returns in stage A (output_type). The schema is also written into instructions (D-4)."""
    model_config = ConfigDict(extra="ignore")
    issue_id: str
    category: Category
    labels: list[str] = Field(default_factory=list)
    duplicate_of: Optional[str] = None
    private_security: bool = False
    rationale: str = ""


class IssueTriage(BaseModel):
    issue_id: str
    category: Optional[Category] = None
    labels: list[str] = Field(default_factory=list)          # proposed (before gate)
    applied_labels: list[str] = Field(default_factory=list)  # applied after gate
    duplicate_of: Optional[str] = None
    private_security: bool = False
    secret_pattern_hits: list[SecretHit] = Field(default_factory=list)
    model_category: Optional[Category] = None
    rationale: str = ""

    def is_security(self) -> bool:
        return self.category == "security" or self.private_security or bool(self.secret_pattern_hits)


class GeneratedWith(BaseModel):
    provider: str = ""
    model: str = ""
    openminion_version: str = ""


class TriageReport(BaseModel):
    schema_version: Literal["1"]
    session_id: Optional[str] = None
    items: list[IssueTriage] = Field(min_length=1)
    generated_with: GeneratedWith = Field(default_factory=GeneratedWith)
    notes: list[str] = Field(default_factory=list)


class GateDecision(BaseModel):
    decision: Decision
    policy_rule: str
    reason: str


class AuditRecord(BaseModel):
    ts: str
    run_id: Optional[str] = None
    session_id: str
    tool_name: str
    args: dict
    approval_id: Optional[str] = None
    decision: Decision
    policy_rule: str
    reason: str
    prev_hash: str


class RunFact(BaseModel):
    stage: Literal["A", "B", "followup-A", "followup-B"]
    issue_id: str
    run_id: Optional[str] = None
    session_id: str
    provider: str = ""
    model: str = ""
    stats: dict = Field(default_factory=dict)
    duration_s: float = 0.0
    respond_kind: Optional[str] = None
    run_state: Optional[str] = None
    error: Optional[Literal["ProviderError", "TurnTimeoutError", "AgentOutputValidationError"]] = None
    raw_text: Optional[str] = None


class Policy(BaseModel):
    allowed_labels: list[str]
    close_requires_flag: bool = True
    close_allowed_categories: list[Category] = Field(default_factory=lambda: ["spam"])
    deny_writes_on_security: bool = True
