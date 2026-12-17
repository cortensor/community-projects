"""Typed output models for BriefForge.

The research brief the agent returns. Every key finding must cite at least
one fetched source URL; the agent is instructed to enforce this.
"""

from pydantic import BaseModel, Field


class Finding(BaseModel):
    """One verifiable claim from the research, with its sources."""

    claim: str = Field(description="A single verifiable claim, one sentence.")
    citations: list[str] = Field(
        default_factory=list,
        description="URLs of fetched sources that support this claim.",
    )


class SourceRef(BaseModel):
    """A source the agent actually fetched and used."""

    title: str
    url: str


class ResearchBrief(BaseModel):
    """The structured research brief returned by the agent."""

    topic: str
    executive_summary: str = Field(description="3-5 sentences, no new claims.")
    key_findings: list[Finding] = Field(
        description="Every finding cites at least one fetched source URL."
    )
    sources: list[SourceRef] = Field(
        description="Only sources the agent fetched with fetch_url."
    )
    open_questions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(
        default_factory=list,
        description="What could not be verified, and why.",
    )
