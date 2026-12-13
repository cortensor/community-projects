"""Credential and secret redactor for telemetry traces and Markdown exports."""

from __future__ import annotations

import os
import re
from typing import Any, Iterable

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gsk_[A-Za-z0-9]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
)

_ENV_SECRET_KEYS = (
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "CORTENSOR_API_KEY",
    "CORTENSOR_PORTAL_API_KEY",
    "GITHUB_TOKEN",
)


def _collect_env_secrets() -> list[str]:
    values: list[str] = []
    for key in _ENV_SECRET_KEYS:
        val = os.environ.get(key, "").strip()
        if len(val) >= 6:
            values.append(val)
    return values


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Replace token patterns and configured environment secrets with [REDACTED]."""
    cleaned = text
    for secret in [*_collect_env_secrets(), *(s.strip() for s in extra_secrets if s and len(s.strip()) >= 6)]:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def redact_payload(obj: Any, extra_secrets: Iterable[str] = ()) -> Any:
    """Recursively redact secrets inside nested dicts, lists, and strings."""
    if isinstance(obj, str):
        return redact_text(obj, extra_secrets)
    if isinstance(obj, list):
        return [redact_payload(item, extra_secrets) for item in obj]
    if isinstance(obj, tuple):
        return [redact_payload(item, extra_secrets) for item in obj]
    if isinstance(obj, dict):
        return {str(k): redact_payload(v, extra_secrets) for k, v in obj.items()}
    return obj
