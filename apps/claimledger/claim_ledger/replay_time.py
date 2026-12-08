"""Deterministic timestamps for captured model replay."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json


def replay_checked_at(evidence_rows: list[dict[str, object]]) -> str | None:
    """Return a stable synthetic check time derived only from replay inputs.

    Replay must never imply a fresh check occurred. The artifact labels this run
    as replay and model_run=false; this timestamp is deterministic provenance,
    not the wall-clock time of a new verification.
    """

    if not evidence_rows:
        return None
    digest = hashlib.sha256(
        json.dumps(evidence_rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    seconds = int(digest[:8], 16) % 31_536_000
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()


def validate_capture_checked_at(value: object) -> str | None:
    """Validate an optional timestamp copied into a replay capture file."""

    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("checked_at must be an ISO-8601 string or null")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("checked_at must include a timezone")
    return parsed.isoformat()
