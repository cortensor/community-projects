"""Review schema and check-result models."""
from __future__ import annotations

import json
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Severity(StrEnum):
    critical = "critical"
    major = "major"
    minor = "minor"
    nit = "nit"


class FindingStatus(StrEnum):
    upheld = "upheld"
    misplaced = "misplaced"
    fabricated = "fabricated"
    unsupported = "unsupported"


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str
    line_start: int = Field(ge=1)
    line_end: int
    quote: str
    claim: str = Field(min_length=1)
    severity: Severity
    severity_reason: str = ""
    symbols: list[str] = []
    outside_diff: bool = False
    suggested_patch: str | None = None

    @model_validator(mode="after")
    def _line_order(self) -> Finding:
        if self.line_end < self.line_start:
            raise ValueError("line_end must be >= line_start")
        return self


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    no_issues_found: bool
    findings: list[Finding] = []

    @model_validator(mode="after")
    def _no_issues_means_no_findings(self) -> Review:
        if self.no_issues_found and self.findings:
            raise ValueError("no_issues_found is true but findings is not empty")
        return self


class CheckOutcome(BaseModel):
    name: str
    passed: bool
    detail: str


class FindingCheck(BaseModel):
    index: int
    status: FindingStatus
    outcomes: list[CheckOutcome]
    corrected_line_start: int | None = None
    corrected_line_end: int | None = None
    patch_applies: bool | None = None  # None = no patch given


class ReviewCheck(BaseModel):
    checks_version: str
    schema_valid: bool
    schema_error: str | None = None
    findings: list[FindingCheck] = []
    fabricated: int = 0
    passed: int = 0  # upheld + misplaced
    unsupported: int = 0
    mechanically_acceptable: bool = False


def validation_text(exc: ValidationError) -> str:
    """Stable across pydantic versions: only location and error type, no values, URLs or prose."""
    parts = []
    for err in exc.errors(include_url=False):
        loc = ".".join(str(x) for x in err["loc"]) or "<root>"
        text = f"{loc}: {err['type']}"
        if err["type"] == "value_error":
            msg = str(err.get("msg", ""))
            for fixed in ("no_issues_found is true but findings is not empty",
                          "line_end must be >= line_start"):
                if fixed in msg:
                    text += f" ({fixed})"
        parts.append(text)
    return "; ".join(parts)


_validation_text = validation_text  # private alias kept for older imports


def parse_review(raw_text: str) -> tuple[Review | None, str | None]:
    """Strictly parse a review: the whole text must be one JSON object. Never raises.
    The error text is stored in the check and re-compared byte-exact by verify, so it must not
    depend on library versions."""
    try:
        data = json.loads(raw_text.strip())
    except json.JSONDecodeError as exc:
        return None, f"not a single JSON object: invalid JSON at line {exc.lineno} column {exc.colno}"
    except RecursionError:
        return None, "not a single JSON object: nesting too deep"
    except ValueError:
        return None, "not a single JSON object: number too large"
    if not isinstance(data, dict):
        kind = {list: "list", str: "str", bool: "bool", int: "int", float: "float",
                type(None): "null"}.get(type(data), "value")
        return None, f"not a single JSON object: top level is {kind}"
    try:
        return Review.model_validate(data), None
    except ValidationError as exc:
        return None, validation_text(exc)
