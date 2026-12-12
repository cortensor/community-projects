"""Numeric grounding verification for generated Cortensor morning reports."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable
from night_shift.observability import capture_handled


_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_MONTH_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:,\s*\d{4})?\b",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_WINDOW_RE = re.compile(r"\b(?:5|10|15|30|60|180|360|720|1440)m\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?%?")


def mask_iso_dates(text: str, placeholder: str = " <DATE> ") -> str:
    """Replace every ``YYYY-MM-DD`` date so its digits are not read as metric claims."""
    return _DATE_RE.sub(placeholder, text)


def numbers_in(text: str) -> list[float]:
    """Numeric values in ``text`` as the grounding check reads them (dates, times and windows masked)."""
    scrubbed = _TIME_RE.sub(" <TIME> ", _MONTH_DATE_RE.sub(" <DATE> ", mask_iso_dates(text)))
    scrubbed = _WINDOW_RE.sub(" <WIN> ", scrubbed)
    values: list[float] = []
    for match in _NUMBER_RE.finditer(scrubbed):
        try:
            values.append(float(match.group(0).rstrip("%").replace(",", "")))
        except ValueError:
            continue
    return values


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    checked_numbers: list[str]
    ungrounded_numbers: list[str]
    allowed_count: int


def _build_allowed_numbers(
    metrics: dict[str, float],
    extra_values: Iterable[float] = (),
) -> list[float]:
    allowed: set[float] = set()
    for name, value in metrics.items():
        if math.isnan(value) or math.isinf(value):
            continue
        allowed.add(float(value))
        allowed.add(round(float(value), 2))
        allowed.add(round(float(value), 1))
        allowed.add(float(round(value)))
        if name.endswith("_ms"):
            sec = float(value) / 1000.0
            allowed.add(sec)
            allowed.add(round(sec, 2))
            allowed.add(round(sec, 1))
    for extra in extra_values:
        if not (math.isnan(extra) or math.isinf(extra)):
            allowed.add(float(extra))
            allowed.add(round(float(extra), 2))
            allowed.add(round(float(extra), 1))
    return sorted(allowed)


def _matches_any(candidate: float, allowed: list[float], rel_tol: float) -> bool:
    for ref in allowed:
        if ref == 0.0:
            if abs(candidate) <= 1e-9:
                return True
            continue
        if abs(candidate - ref) <= max(1e-6, abs(ref) * rel_tol):
            return True
    return False


def verify_report_grounding(
    text: str,
    metrics: dict[str, float],
    *,
    extra_values: Iterable[float] = (),
    rel_tol: float = 0.015,
) -> GroundingResult:
    """Verify every numeric literal in ``text`` traces back to ``metrics`` or ``extra_values``.

    ISO dates (``YYYY-MM-DD``) and clock times (``HH:MM``) are masked before scanning so
    timestamps in the header do not cause false positives.
    """
    scrubbed = mask_iso_dates(text)
    scrubbed = _MONTH_DATE_RE.sub(" <DATE> ", scrubbed)
    scrubbed = _TIME_RE.sub(" <TIME> ", scrubbed)
    scrubbed = _WINDOW_RE.sub(" <WIN> ", scrubbed)

    allowed = _build_allowed_numbers(metrics, extra_values)
    checked: list[str] = []
    ungrounded: list[str] = []

    for match in _NUMBER_RE.finditer(scrubbed):
        token = match.group(0)
        cleaned = token.rstrip("%").replace(",", "")
        try:
            value = float(cleaned)
        except ValueError as exc:
            capture_handled(exc, "grounding.py:92")
            continue
        checked.append(token)
        # Allow both signed and unsigned representation if delta/negative appears
        if not (_matches_any(value, allowed, rel_tol) or _matches_any(abs(value), allowed, rel_tol)):
            ungrounded.append(token)

    return GroundingResult(
        ok=len(ungrounded) == 0,
        checked_numbers=checked,
        ungrounded_numbers=ungrounded,
        allowed_count=len(allowed),
    )
