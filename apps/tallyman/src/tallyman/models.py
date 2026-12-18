"""Records Tallyman reads, produces and stores. Everything round-trips through JSON."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

VerdictName = Literal[
    "ACCEPTED", "REJECTED", "VACUOUS", "NOT_VERIFIABLE_HERE", "NOT_SHIPPED", "PROBE_ERROR"
]
CheckScope = Literal["here", "provider-scripted", "env-missing"]


class MergedPR(BaseModel):
    number: int
    merge_sha: str
    first_release: str | None = None


class Comment(BaseModel):
    author: str
    created: str
    body: str


class Thread(BaseModel):
    number: int
    title: str
    url: str
    state: str = "OPEN"
    labels: list[str] = Field(default_factory=list)
    body: str = ""
    comments: list[Comment] = Field(default_factory=list)

    def as_text(self, max_chars: int = 60_000) -> str:
        parts = [f"# Issue #{self.number}: {self.title}\n{self.url}\n\n{self.body}"]
        for c in self.comments:
            parts.append(f"\n---\n**{c.author}** ({c.created[:10]}):\n{c.body}")
        text = "\n".join(parts)
        return text if len(text) <= max_chars else text[: max_chars - 40] + "\n\n[thread truncated]"


class IssueCase(BaseModel):
    number: int
    title: str
    url: str
    acceptance_note: str
    merged_prs: list[MergedPR] = Field(default_factory=list)
    r_prev: str | None = None
    r_fix: str | None = None
    not_shipped_reason: str | None = None

    @property
    def shipped(self) -> bool:
        return self.r_fix is not None and self.not_shipped_reason is None


class Check(BaseModel):
    id: str
    claim: str = ""
    passed: bool = Field(default=False, alias="pass")
    observed: str = ""
    bug_specific: bool = False
    scope: CheckScope = "here"

    model_config = {"populate_by_name": True}


class ProbeRun(BaseModel):
    version: str
    platform: str
    python: str = ""
    import_path: str = ""
    wheel_sha256: str | None = None
    record_ok: int | None = None
    record_files: int | None = None
    checks: list[Check] = Field(default_factory=list)
    exit_code: int = 0
    seconds: float = 0.0
    stdout_tail: str = ""
    stderr_tail: str = ""

    def check(self, check_id: str) -> Check | None:
        return next((c for c in self.checks if c.id == check_id), None)

    @property
    def crashed(self) -> bool:
        return not self.checks or all(c.id == "crash" for c in self.checks)


class Verdict(BaseModel):
    issue: int
    verdict: VerdictName
    reasons: list[str] = Field(default_factory=list)
    r_prev: str | None = None
    r_fix: str | None = None
    prev: ProbeRun | None = None
    fix: ProbeRun | None = None
    linux_fix: ProbeRun | None = None
    probe_sha256: str | None = None
    decided_at: str = ""
