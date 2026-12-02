"""Structured Pydantic output models for the Evidence Brief Agent."""

from __future__ import annotations

from pydantic import BaseModel, Field


class QuantitativeCheck(BaseModel):
    metric: str = Field(description="Name of the computed metric or threshold")
    value: float = Field(description="Numeric result")
    unit: str = Field(default="%", description="Unit of measure")
    formula: str = Field(description="Exact formula and inputs used")


class EvidenceBrief(BaseModel):
    topic: str = Field(description="Market or research question being verified")
    verdict_direction: str = Field(
        description="Directional assessment: upward, downward, or neutral"
    )
    confidence: str = Field(description="low, medium, or high")
    primary_source_url: str = Field(description="Direct machine-readable primary URL")
    as_of_utc: str = Field(description="ISO-8601 UTC timestamp of data retrieval")
    key_facts: list[str] = Field(description="Dated quantitative primary facts")
    calculations: list[QuantitativeCheck] = Field(default_factory=list)
    summary_note: str = Field(
        description="Concise single-claim evidence note suitable for peer review"
    )
