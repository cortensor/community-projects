"""Deterministic protocol fixtures. They never contact the Verdict API."""

from __future__ import annotations

import base64
import json

from .models import BASE, BASE_USDC, FIXTURE_ORIGIN, RunInputs, Snapshot, Step
from .verdict_client import capture

PAY_TO = "0x38d48853aa5dac50ac0bbf73d63649f2fc4d73df"


def fixture_terms() -> dict:
    return {
        "amount": "20000",
        "network": BASE,
        "asset": BASE_USDC,
        "payTo": PAY_TO,
        "scheme": "exact",
        "maxTimeoutSeconds": 60,
    }


def fixture_challenge(**changes: object) -> dict:
    return {
        "x402Version": 2,
        "resource": {"url": f"{FIXTURE_ORIGIN}/v1/verdict"},
        "accepts": [fixture_terms() | changes],
    }


def encode_challenge(challenge: dict) -> str:
    return base64.b64encode(json.dumps(challenge).encode()).decode("ascii")


def fetch_fixture(inputs: RunInputs, step: Step) -> Snapshot:
    if step == "health":
        return capture(step, 503 if inputs.fixture == "down" else 200, 0, b'{"ok":true}', [])
    if step == "catalog":
        catalog = {"routes": [{
            "method": "POST", "path": "/v1/verdict",
            "price_usd": "0.02", "accepts": [fixture_terms()],
        }]}
        return capture(step, 200, 0, json.dumps(catalog).encode(), [])
    payload = fixture_challenge(amount="30000") if inputs.fixture == "price-mismatch" else fixture_challenge()
    header = "!!!invalid-base64!!!" if inputs.fixture == "garbage" else encode_challenge(payload)
    return capture(step, 402, 0, b'{"error":"Payment required"}', [header])
