from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Issue(BaseModel):
    id: str
    title: str
    body: str
    labels: list[str] = Field(default_factory=list)
    language: str = ""
    signals: dict[str, float] = Field(default_factory=dict)

    def summary_line(self) -> str:
        labels = ", ".join(self.labels) if self.labels else "unlabelled"
        return f"{self.id}: {self.title} [{labels}] ({self.language or 'unknown'})"


class TriageDecision(BaseModel):
    issue_id: str
    severity: Severity
    category: str
    summary: str
    next_action: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"## {self.issue_id} — {self.severity.value}",
            "",
            f"- category: {self.category}",
            f"- summary: {self.summary}",
            f"- next action: {self.next_action}",
            f"- confidence: {self.confidence:.2f}",
        ]
        if self.evidence:
            lines.append("- evidence:")
            lines.extend(f"  - {item}" for item in self.evidence)
        return "\n".join(lines)
