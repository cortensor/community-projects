"""Secret redaction helpers for headers, text and JSON payloads."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_SENSITIVE_HEADERS = {
    "authorization",
    "x-api-key",
    "api-key",
    "cookie",
    "set-cookie",
    "proxy-authorization",
    "x-auth-token",
}
_BEARER_SCHEME = re.compile(r"^(?P<scheme>[A-Za-z][A-Za-z0-9_-]*)\s+(?P<token>.+)$")
_API_KEY_PATTERN = re.compile(
    r"(?i)((?:[\"']?(?:x-api-key|api[_-]?key)[\"']?\s*[:=]\s*[\"']?))([A-Za-z0-9_\-]{4,})"
)
_SK_PATTERN = re.compile(r"sk-(?:ant-)?[A-Za-z0-9_\-]{4,}")
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+([A-Za-z0-9._\-]+)")


def mask_secret(secret: str) -> str:
    """Mask a secret while keeping a short head/tail hint for troubleshooting."""

    if not secret:
        return ""
    if len(secret) <= 8:
        return "***"
    return f"{secret[:4]}...{secret[-4:]}"


def _mask_header_value(name: str, value: str) -> str:
    if not value:
        return ""
    if name in {"authorization", "proxy-authorization"}:
        match = _BEARER_SCHEME.match(value)
        if match and match.group("scheme").lower() == "bearer":
            return f"{match.group('scheme')} {mask_secret(match.group('token'))}"
    return mask_secret(value)


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Return a copy of ``headers`` with sensitive values masked case-insensitively."""

    redacted: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() in _SENSITIVE_HEADERS:
            redacted[key] = _mask_header_value(key.lower(), str(value))
        else:
            redacted[key] = value
    return redacted


def redact_text_secrets(text: str) -> str:
    """Mask accidental credentials (API keys and Bearer tokens) inside free text."""

    def _mask_api_key(match: re.Match[str]) -> str:
        return f"{match.group(1)}{mask_secret(match.group(2))}"

    def _mask_bearer(match: re.Match[str]) -> str:
        return f"Bearer {mask_secret(match.group(1))}"

    def _mask_sk(match: re.Match[str]) -> str:
        return mask_secret(match.group(0))

    redacted = _API_KEY_PATTERN.sub(_mask_api_key, text)
    redacted = _SK_PATTERN.sub(_mask_sk, redacted)
    return _BEARER_PATTERN.sub(_mask_bearer, redacted)


def redact_json_payload(payload: Any) -> Any:
    """Recursively redact all string values inside a JSON-compatible payload."""

    if isinstance(payload, str):
        return redact_text_secrets(payload)
    if isinstance(payload, dict):
        return {key: redact_json_payload(value) for key, value in payload.items()}
    if isinstance(payload, list | tuple):
        return [redact_json_payload(item) for item in payload]
    return payload
