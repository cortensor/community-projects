"""Pure deterministic date extraction and temporal expressions. Zero OpenMinion imports."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_WEEKDAY_MAP: dict[str, int] = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}

_MONTH_PAT = "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True))
_WEEKDAY_PAT = "|".join(sorted(_WEEKDAY_MAP.keys(), key=len, reverse=True))

_ISO_RE = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
_MDY_TEXT_RE = re.compile(
    rf"\b({_MONTH_PAT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{{4}}))?\b",
    re.IGNORECASE,
)
_DMY_TEXT_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_PAT})\.?(?:\s*,?\s*(\d{{4}}))?\b",
    re.IGNORECASE,
)
_SLASH_RE = re.compile(r"(?<![\d./-])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d./-])")
_SHORT_DASH_RE = re.compile(r"(?<![\d-])(\d{1,2})-(\d{1,2})(?![\d-])")
_WEEKDAY_RE = re.compile(
    rf"\b(?:(next|this)\s+)?({_WEEKDAY_PAT})\b",
    re.IGNORECASE,
)
_REL_DAYS_RE = re.compile(r"\bin\s+(\d{1,2})\s+(day|days|week|weeks)\b", re.IGNORECASE)
_EOW_RE = re.compile(r"\b(?:eow|end\s+of\s+(?:the\s+)?week)\b", re.IGNORECASE)
_EOM_RE = re.compile(r"\b(?:eom|end\s+of\s+(?:the\s+)?month)\b", re.IGNORECASE)

_VAGUE_TEMPORAL_RE = re.compile(
    r"\b(?:q[1-4]|eod|end\s+of\s+(?:the\s+)?day|next\s+sprint|this\s+sprint|"
    r"next\s+quarter|next\s+month|later\s+this\s+month|soon|asap|tbd)\b",
    re.IGNORECASE,
)

_FROM_TO_RE = re.compile(
    r"\bfrom\s+([^\n.,;]+?)\s+(?:to|->|until)\s+([^\n.,;]+)",
    re.IGNORECASE,
)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _in_window(candidate: date, meeting_date: date) -> bool:
    return (meeting_date - timedelta(days=120)) <= candidate <= (meeting_date + timedelta(days=365))


def _resolve_yearless(month: int, day: int, meeting_date: date) -> set[date]:
    out: set[date] = set()
    for year in (meeting_date.year - 1, meeting_date.year, meeting_date.year + 1):
        cand = _safe_date(year, month, day)
        if cand is not None and _in_window(cand, meeting_date):
            out.add(cand)
    return out


def date_candidates(text: str, meeting_date: date) -> set[date]:
    """Extract plausible calendar dates referenced in text relative to meeting_date."""
    out: set[date] = set()

    for m in _ISO_RE.finditer(text):
        cand = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if cand is not None:
            out.add(cand)

    for m in _MDY_TEXT_RE.finditer(text):
        month = _MONTH_MAP[m.group(1).lower()]
        day = int(m.group(2))
        if m.group(3):
            cand = _safe_date(int(m.group(3)), month, day)
            if cand is not None:
                out.add(cand)
        else:
            out.update(_resolve_yearless(month, day, meeting_date))

    for m in _DMY_TEXT_RE.finditer(text):
        day = int(m.group(1))
        month = _MONTH_MAP[m.group(2).lower()]
        if m.group(3):
            cand = _safe_date(int(m.group(3)), month, day)
            if cand is not None:
                out.add(cand)
        else:
            out.update(_resolve_yearless(month, day, meeting_date))

    for m in _SLASH_RE.finditer(text):
        a = int(m.group(1))
        b = int(m.group(2))
        yr_raw = m.group(3)
        if yr_raw:
            year = int(yr_raw) if len(yr_raw) == 4 else 2000 + int(yr_raw)
            for mon, dy in ((a, b), (b, a)):
                cand = _safe_date(year, mon, dy)
                if cand is not None:
                    out.add(cand)
        else:
            for mon, dy in ((a, b), (b, a)):
                out.update(_resolve_yearless(mon, dy, meeting_date))

    for m in _SHORT_DASH_RE.finditer(text):
        a = int(m.group(1))
        b = int(m.group(2))
        for mon, dy in ((a, b), (b, a)):
            out.update(_resolve_yearless(mon, dy, meeting_date))

    lower = text.casefold()
    if re.search(r"\btoday\b", lower):
        out.add(meeting_date)
    if re.search(r"\btomorrow\b", lower):
        out.add(meeting_date + timedelta(days=1))
    if re.search(r"\byesterday\b", lower):
        out.add(meeting_date - timedelta(days=1))

    if _EOW_RE.search(text):
        wd = meeting_date.weekday()
        fri_delta = (4 - wd) if wd <= 4 else (4 - wd + 7)
        sun_delta = (6 - wd) if wd <= 6 else 0
        out.add(meeting_date + timedelta(days=fri_delta))
        out.add(meeting_date + timedelta(days=sun_delta))

    if _EOM_RE.search(text):
        last_day = calendar.monthrange(meeting_date.year, meeting_date.month)[1]
        out.add(date(meeting_date.year, meeting_date.month, last_day))

    for m in _WEEKDAY_RE.finditer(text):
        mod = (m.group(1) or "").lower()
        target_wd = _WEEKDAY_MAP[m.group(2).lower()]
        delta = (target_wd - meeting_date.weekday()) % 7
        base = meeting_date + timedelta(days=delta)
        out.add(base)
        if mod == "next" or delta == 0:
            step = 7 if delta == 0 else delta + 7
            out.add(meeting_date + timedelta(days=step))

    for m in _REL_DAYS_RE.finditer(text):
        count = int(m.group(1))
        unit = m.group(2).lower()
        if unit.startswith("week"):
            out.add(meeting_date + timedelta(weeks=count))
        else:
            out.add(meeting_date + timedelta(days=count))

    return out


def has_temporal_expr(text: str) -> bool:
    """Return True if text includes a non-calendar vague temporal token."""
    return bool(_VAGUE_TEMPORAL_RE.search(text))


def prior_dates_after_from(text: str, meeting_date: date) -> tuple[set[date], set[date]]:
    """Return (from_dates, target_dates) for explicit 'from X to Y' move phrasing."""
    from_dates: set[date] = set()
    to_dates: set[date] = set()
    for m in _FROM_TO_RE.finditer(text):
        from_dates.update(date_candidates(m.group(1), meeting_date))
        to_dates.update(date_candidates(m.group(2), meeting_date))
    return from_dates, to_dates
