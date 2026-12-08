"""Offline captured-model replay with strict schema validation."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .models import AtomicClaim, EvidenceMode

CAPTURE_SCHEMA_VERSION = 1


def validate_capture(payload: dict[str, object]) -> dict[str, AtomicClaim]:
    if payload.get("schema_version") != CAPTURE_SCHEMA_VERSION:
        raise ValueError(f"replay schema_version must be {CAPTURE_SCHEMA_VERSION}")
    if payload.get("model_run") is not True:
        raise ValueError("replay capture must record that a real model run produced it")
    rows = payload.get("claims")
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("replay capture must contain exactly one atomic claim")
    try:
        claim = AtomicClaim.model_validate(rows[0])
    except ValidationError as exc:
        raise ValueError(f"invalid replay claim: {exc}") from exc
    if claim.claim_id != "C001":
        raise ValueError("single-claim replay must use claim_id C001")
    return {"C001": claim}


def load_capture(path: str | Path) -> dict[str, AtomicClaim]:
    capture_path = Path(path).expanduser().resolve()
    try:
        payload = json.loads(capture_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read replay capture {capture_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("replay capture must be a JSON object")
    return validate_capture(payload)


def evidence_mode_for_replay() -> EvidenceMode:
    return EvidenceMode.REPLAY
