from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Finding(BaseModel):
    rule_id: str = Field(..., description="Stable rule identifier (e.g., PA-SEC-001)")
    severity: Severity
    file_path: str
    line_number: Optional[int] = None
    summary: str
    evidence: str = Field(..., description="Redacted snippet proving the finding")
    remediation: str


class AuditScorecard(BaseModel):
    target_path: str
    files_scanned: int
    score: int = Field(..., ge=0, le=100)
    passed: bool
    findings: List[Finding] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    model_summary: Optional[str] = None

    @property
    def verdict(self) -> str:
        if not self.passed:
            return "FAIL"
        return "PASS" if self.score >= 85 else "WARN"

    def to_dict(self) -> dict:
        data = self.model_dump(mode="json")
        data["verdict"] = self.verdict
        return data
