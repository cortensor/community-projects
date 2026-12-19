"""Structured output models for a Preflight submission review.

The models validate the agent's final JSON. Field validators keep the review
usable across models that return a list instead of a string or omit an empty
``fix`` field.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        parts = [str(item).strip() for item in value if str(item).strip()]
        return " ".join(parts)
    if isinstance(value, dict):
        return "; ".join(f"{k}: {v}" for k, v in value.items())
    return str(value).strip()


class Criterion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="One of the rubric ids given in the instructions.")
    status: Literal["pass", "warn", "fail"] = "warn"
    evidence: str = Field(default="", description="Short quote or fact from the collected repo data. Never invent.")

    @field_validator("evidence", mode="before")
    @classmethod
    def _coerce_text(cls, value: Any) -> str:
        return _as_text(value)

    @field_validator("status", mode="before")
    @classmethod
    def _coerce_status(cls, value: Any) -> str:
        text = str(value or "").strip().lower()
        return text if text in {"pass", "warn", "fail"} else "warn"


class SubmissionReview(BaseModel):
    model_config = ConfigDict(extra="ignore")

    repo: str = Field(default="", description="Repository name or path being reviewed.")
    verdict: Literal["ready", "needs_work", "not_ready"] = "needs_work"
    score: int = Field(default=0, ge=0, le=100)
    summary: str = Field(default="", description="Two sentences at most.")
    criteria: list[Criterion] = Field(default_factory=list)
    top_fixes: list[str] = Field(default_factory=list, description="At most three fixes, most important first.")
    sdk_usage_note: str = Field(default="", description="One sentence on how the project uses the OpenMinion 0.1 SDK.")

    @field_validator("repo", "summary", "sdk_usage_note", mode="before")
    @classmethod
    def _coerce_text(cls, value: Any) -> str:
        return _as_text(value)

    @field_validator("verdict", mode="before")
    @classmethod
    def _coerce_verdict(cls, value: Any) -> str:
        text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
        mapping = {
            "ready": "ready",
            "pass": "ready",
            "needs_work": "needs_work",
            "needs_work_more": "needs_work",
            "not_ready": "not_ready",
            "fail": "not_ready",
        }
        return mapping.get(text, "needs_work")

    @field_validator("score", mode="before")
    @classmethod
    def _coerce_score(cls, value: Any) -> int:
        try:
            number = int(round(float(value)))
        except (TypeError, ValueError):
            return 0
        return max(0, min(100, number))

    @field_validator("top_fixes", mode="before")
    @classmethod
    def _coerce_fixes(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()][:3]
        return []

    @model_validator(mode="after")
    def _fill_missing_criteria(self) -> "SubmissionReview":
        present = {item.id for item in self.criteria}
        for cid, _description in RUBRIC:
            if cid not in present:
                self.criteria.append(
                    Criterion(
                        id=cid,
                        status="warn",
                        evidence="The model did not return this criterion; treat it as unverified.",
                    )
                )
        order = [cid for cid, _ in RUBRIC]
        self.criteria.sort(key=lambda item: order.index(item.id) if item.id in order else len(order))
        return self

    def by_id(self, criterion_id: str) -> Criterion | None:
        for item in self.criteria:
            if item.id == criterion_id:
                return item
        return None


RUBRIC = [
    ("readme_setup_and_run", "README has setup/install and run instructions plus an OpenMinion SDK workflow explanation."),
    ("license", "A license file is present (MIT or similar)."),
    ("secrets_and_gitignore", "No hard-coded secrets were found and .gitignore covers .env files."),
    ("tests", "Automated tests exist, or the repo clearly states how it was verified."),
    ("working_example", "At least one concrete runnable example or entrypoint is included."),
    ("demo_video", "A 1-5 minute demo video link (YouTube/Vimeo/Loom or a video file) is referenced."),
    ("building_blocks_tested", "BUILDING BLOCKS TESTED note lists what was used, what worked and what did not."),
    ("what_we_learned", "WHAT WE LEARNED note gives concrete, actionable product feedback."),
    ("openminion_sdk_usage", "Code imports the OpenMinion 0.1 Python SDK and pins a 0.1.x version."),
]


def rubric_text() -> str:
    return "\n".join(f"- {cid}: {desc}" for cid, desc in RUBRIC)
