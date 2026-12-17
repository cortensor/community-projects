"""Schemas for a precheck and its recorded HTTP observations."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LIVE_ORIGIN = "https://162-35-56-112.sslip.io"
FIXTURE_ORIGIN = "https://verdictgate.example"
BASE_USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
BASE = "eip155:8453"
UINT256_MAX = 2**256 - 1
DEFAULT_BUDGET = 25_000
BODY_LIMIT = 32_768
HEADER_LIMIT = 8_192

Step = Literal["health", "catalog", "challenge"]
STEPS: tuple[Step, ...] = ("health", "catalog", "challenge")
ROUTES = {
    "health": ("GET", "/health"),
    "catalog": ("GET", "/catalog"),
    "challenge": ("POST", "/v1/verdict"),
}
TOOL_NAMES = {
    "health": "check_verdict_api_health",
    "catalog": "fetch_verdict_catalog",
    "challenge": "probe_verdict_challenge",
}
Fixture = Literal["match", "price-mismatch", "garbage", "down"]
Decision = Literal["CLEAR", "HOLD"]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RunInputs(Schema):
    target: str = Field(min_length=1, max_length=160)
    budget_atomic: int = Field(ge=0, le=UINT256_MAX)
    source: Literal["live", "fixture"]
    fixture: Fixture | None = None

    @field_validator("target")
    @classmethod
    def public_target(cls, value: str) -> str:
        if not value.isprintable() or not value.strip():
            raise ValueError("Target must contain printable text.")
        return value

    @model_validator(mode="after")
    def source_matches_fixture(self) -> RunInputs:
        if (self.source == "fixture") != (self.fixture is not None):
            raise ValueError("Select a fixture only for fixture transport.")
        return self

    @property
    def origin(self) -> str:
        return LIVE_ORIGIN if self.source == "live" else FIXTURE_ORIGIN


class Snapshot(Schema):
    step: Step
    status: int | None = Field(default=None, ge=100, le=599)
    latency_ms: int = Field(default=0, ge=0)
    error: str | None = Field(default=None, max_length=160)
    body_b64: str = Field(default="", max_length=(BODY_LIMIT + 2) // 3 * 4)
    payment_required: list[Annotated[str, Field(max_length=HEADER_LIMIT)]] = Field(
        default_factory=list, max_length=2,
    )


class Terms(Schema):
    amount_atomic: int = Field(gt=0, le=UINT256_MAX)
    network: str
    asset: str
    pay_to: str
    scheme: str
    timeout_seconds: int | None
    extra: dict[str, str]


class PrecheckReport(Schema):
    target: str
    budget_atomic: int
    outcome: Literal["incomplete", "hold", "clear"] = "incomplete"
    reason: str = "workflow_incomplete"
    detail: str = "No terminal precheck result yet."
    service_alive: bool = False
    catalog: Terms | None = None
    challenge: Terms | None = None
    challenge_resource: str | None = None
    differences: list[str] = Field(default_factory=list)
    payment_made: Literal[False] = False
    risk_score: None = None


def atomic_amount(value: object, *, allow_zero: bool = False) -> int:
    """Parse exactly one unsigned, canonical integer in the uint256 range."""
    if isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]{0,77}", value):
        value = int(value)
    minimum = 0 if allow_zero else 1
    if type(value) is not int or not minimum <= value <= UINT256_MAX:
        raise ValueError("Expected a canonical integer amount in range")
    return value
