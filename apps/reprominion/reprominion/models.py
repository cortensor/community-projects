"""Pydantic models shared by the ReproMinion workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

CriterionKind = Literal[
    "exit_nonzero",
    "exit_zero",
    "stdout_contains",
    "stderr_contains",
    "combined_contains",
    "stdout_not_contains",
    "stderr_not_contains",
    "combined_not_contains",
]

_VALUE_KINDS = {
    "stdout_contains",
    "stderr_contains",
    "combined_contains",
    "stdout_not_contains",
    "stderr_not_contains",
    "combined_not_contains",
}


class Criterion(BaseModel):
    """One deterministic pass/fail rule evaluated against a sandbox run."""

    kind: CriterionKind
    value: str | None = None

    @model_validator(mode="after")
    def _value_required_for_contains(self) -> "Criterion":
        if self.kind in _VALUE_KINDS and not (self.value or "").strip():
            raise ValueError(f"criterion {self.kind!r} needs a non-empty value")
        return self


class ReproPlan(BaseModel):
    """The model's reproduction plan. Everything needed to run and judge it."""

    issue_number: int | None = None
    title: str = ""
    bug_summary: str
    package: str = "openminion"
    version: str = "0.1.27"
    script: str
    expectation: str
    criteria: list[Criterion] = Field(
        default_factory=lambda: [Criterion(kind="exit_nonzero")]
    )
    hypothesis: str = ""
    risk_notes: str = ""

    @field_validator("script")
    @classmethod
    def _script_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("script must not be empty")
        return value

    @field_validator("criteria", mode="before")
    @classmethod
    def _criteria_default(cls, value: Any) -> Any:
        if value is None or value == []:
            return [{"kind": "exit_nonzero"}]
        return value

    @model_validator(mode="before")
    @classmethod
    def _coerce_common_alternate_shapes(cls, value: Any) -> Any:
        """Accept near-miss JSON from models while keeping ReproPlan's contract.

        Some provider/model combinations return a slightly different key set
        (``rationale``/``verdict`` instead of ``bug_summary``, or a wrapped
        ``{"plan": {...}}`` object). Mapping those keys keeps a usable plan
        instead of failing the attempt on field names alone; the script itself
        is still required and validated.
        """

        if not isinstance(value, dict):
            return value
        data = dict(value)
        for wrapper in ("repro_plan", "plan", "result", "output"):
            inner = data.get(wrapper)
            if isinstance(inner, dict) and "script" not in data and "script" in inner:
                data = dict(inner)
                break
        if not isinstance(data.get("bug_summary"), str) or not data["bug_summary"].strip():
            for alt in (
                "summary",
                "rationale",
                "objective",
                "bug",
                "description",
                "issue_summary",
                "strategy",
                "verdict",
            ):
                candidate = data.get(alt)
                if isinstance(candidate, str) and candidate.strip():
                    data["bug_summary"] = candidate
                    break
        package = data.get("package")
        if isinstance(package, dict):
            name = package.get("name") or package.get("package")
            version = package.get("version")
            if isinstance(name, str) and name.strip():
                data["package"] = name
            else:
                data.pop("package", None)
            if isinstance(version, str) and version.strip() and not data.get("version"):
                data["version"] = version
        if not isinstance(data.get("script"), str) or not data["script"].strip():
            for alt in ("code", "repro_script", "python", "repro"):
                candidate = data.get(alt)
                if isinstance(candidate, str) and candidate.strip():
                    data["script"] = candidate
                    break
        if not isinstance(data.get("expectation"), str) or not data["expectation"].strip():
            for alt in (
                "expected",
                "expected_behaviour",
                "expected_behavior",
                "expected_result",
                "expected_assertion",
                "correct_behaviour",
            ):
                candidate = data.get(alt)
                if isinstance(candidate, str) and candidate.strip():
                    data["expectation"] = candidate
                    break
            else:
                data["expectation"] = (
                    "the script asserts the issue's documented expected behaviour"
                )
        if "hypothesis" not in data and isinstance(data.get("why"), str):
            data["hypothesis"] = data["why"]
        if "title" not in data and isinstance(data.get("issue_title"), str):
            data["title"] = data["issue_title"]
        if data.get("criteria") in (None, []):
            data["criteria"] = [{"kind": "exit_nonzero"}]
        return data


class Verdict(str, Enum):
    REPRODUCED = "REPRODUCED"
    NOT_REPRODUCED = "NOT_REPRODUCED"
    INCONCLUSIVE = "INCONCLUSIVE"


class RunResult(BaseModel):
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_s: float = 0.0
    script_sha256: str = ""
    timed_out_after_s: float | None = None


class CriterionResult(BaseModel):
    kind: str
    value: str | None = None
    passed: bool
    detail: str = ""


class VerdictEvaluation(BaseModel):
    verdict: Verdict
    reason: str
    criterion_results: list[CriterionResult] = Field(default_factory=list)


class DeterminismCheck(BaseModel):
    runs: int = 1
    identical: bool | None = None
    second_exit_code: int | None = None
    second_timed_out: bool | None = None
    detail: str = ""


class VerdictReport(BaseModel):
    issue: str
    repo: str
    issue_number: int
    issue_title: str = ""
    verdict: Verdict
    reason: str
    attempts: int
    max_attempts: int
    package: str
    version: str
    criteria: list[Criterion] = Field(default_factory=list)
    criterion_results: list[CriterionResult] = Field(default_factory=list)
    exit_code: int | None = None
    timed_out: bool = False
    run_duration_s: float = 0.0
    script_sha256: str = ""
    sandbox_python: str = ""
    env_cached: bool = False
    determinism: DeterminismCheck | None = None
    attempts_detail: list[dict[str, Any]] = Field(default_factory=list)
    model: dict[str, Any] = Field(default_factory=dict)
    timing: dict[str, Any] = Field(default_factory=dict)
    degraded: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    extras: dict[str, Any] = Field(default_factory=dict)
    generated_at: str = ""


class IssueRef(BaseModel):
    repo: str = "openminion/openminion"
    number: int
    url: str = ""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
