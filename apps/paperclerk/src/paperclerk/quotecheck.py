"""Deterministic evidence check: a field survives only if the page says it.

A small local model is good at reading a bill and bad at admitting it did not
find a due date. This module is the referee. It never calls a model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

_MONTHS = {
    name: index
    for index, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}

_ISO_LIKE = re.compile(r"\b(20\d{2})[-./](\d{1,2})[-./](\d{1,2})(?!\d)")
_MONTH_FIRST = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b")
_DAY_FIRST = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(20\d{2})\b")
_NUMBER = re.compile(r"\d[\d,.\s]*\d|\d")


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("​", "")).strip().lower()


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def dates_in(text: str) -> set[date]:
    """Every calendar date written explicitly in ``text``."""

    found: set[date] = set()
    for year, month, day in _ISO_LIKE.findall(text):
        value = _safe_date(int(year), int(month), int(day))
        if value:
            found.add(value)
    for month_name, day, year in _MONTH_FIRST.findall(text):
        month = _MONTHS.get(month_name.lower())
        value = _safe_date(int(year), month, int(day)) if month else None
        if value:
            found.add(value)
    for day, month_name, year in _DAY_FIRST.findall(text):
        month = _MONTHS.get(month_name.lower())
        value = _safe_date(int(year), month, int(day)) if month else None
        if value:
            found.add(value)
    return found


def parse_iso(value: str | None) -> date | None:
    if not value:
        return None
    match = _ISO_LIKE.search(value)
    if not match:
        return None
    year, month, day = match.groups()
    return _safe_date(int(year), int(month), int(day))


def _digits(value: str) -> str:
    """Digits of an amount, ignoring thousands separators and trailing .00."""

    cleaned = re.sub(r"[,\s]", "", value)
    cleaned = re.sub(r"\.0+$", "", cleaned)
    return re.sub(r"\D", "", cleaned)


def amounts_in(text: str) -> set[str]:
    return {_digits(raw) for raw in _NUMBER.findall(text) if _digits(raw)}


@dataclass
class Evidence:
    """Result of checking one model card against its source document."""

    status: str = "verified"
    flags: list[str] = field(default_factory=list)
    due_date: str | None = None
    amount: str | None = None
    quote: str | None = None
    category: str | None = None
    notes: list[str] = field(default_factory=list)

    def flag(self, message: str) -> None:
        self.flags.append(message)
        self.status = "needs_review"


_LURE_PATTERNS = {
    "link": re.compile(r"https?://", re.I),
    "secret request": re.compile(r"card number|password|verification code|the code we send|gift card|\bpin\b", re.I),
    "time pressure": re.compile(r"urgent|within \d+ hours|immediately|or the \w+ will be (returned|closed|suspended)", re.I),
    "pay now": re.compile(r"pay now|click to pay|release the parcel", re.I),
}


def lure_signals(text: str) -> list[str]:
    """Payment-lure signals. Two or more make a document suspicious, whatever the model said."""

    return [name for name, pattern in _LURE_PATTERNS.items() if pattern.search(text)]


def check_card(card: dict, source_text: str) -> Evidence:
    """Keep only what the source text supports; flag everything else."""

    evidence = Evidence()
    page = normalize_space(source_text)

    signals = lure_signals(source_text)
    if len(signals) >= 2:
        evidence.category = "suspicious"
        evidence.notes.append("payment-lure signals: " + ", ".join(signals))

    raw_due = card.get("due_date")
    if raw_due:
        due = parse_iso(str(raw_due))
        if due is None:
            evidence.flag(f"due_date '{raw_due}' is not an ISO date")
        elif due not in dates_in(source_text):
            evidence.flag(f"due_date {due.isoformat()} is not written in the document")
        else:
            evidence.due_date = due.isoformat()

    raw_amount = card.get("amount")
    if raw_amount:
        wanted = _digits(str(raw_amount))
        if not wanted:
            evidence.flag(f"amount '{raw_amount}' has no digits")
        elif wanted not in amounts_in(source_text):
            evidence.flag(f"amount '{raw_amount}' is not written in the document")
        else:
            evidence.amount = str(raw_amount).strip()

    sender = str(card.get("sender") or "").strip()
    tokens = [token for token in re.split(r"[^\w@.-]+", sender.lower()) if len(token) >= 3]
    if not sender or not any(token in page for token in tokens):
        evidence.flag(f"sender '{sender}' does not appear in the document")

    raw_quote = card.get("quote")
    if raw_quote:
        quote = normalize_space(str(raw_quote)).strip(" \"'")
        if quote and quote in page:
            evidence.quote = str(raw_quote).strip()
        else:
            evidence.flag("quote is not verbatim from the document")

    return evidence
