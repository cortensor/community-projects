"""Deterministic signal extraction from a task text.

This runs locally with no model. The agent also gets it as a tool, so a
receipt can show which facts came from the text itself and which came
from the model.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

ERROR_CODE = re.compile(r"\b[A-Z]{1,5}[-_ ]?\d{2,5}\b")
URL = re.compile(r"https?://[^\s)>\"]+")
MONEY = re.compile(
    r"(?:\$|USD|ETB|birr)\s?[\d,]+(?:\.\d+)?|[\d,]+(?:\.\d+)?\s?(?:USD|ETB|birr|dollars?)",
    re.IGNORECASE,
)
DATE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?|"
    r"Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|tomorrow|today|tonight)\b",
    re.IGNORECASE,
)
URGENCY = {
    "urgent": 3, "outage": 3, "down": 3, "breach": 3, "data loss": 3,
    "duplicat": 2, "failing": 2, "error": 2, "blocked": 2, "deadline": 2,
    "customers affected": 2, "merchants affected": 2, "users affected": 2,
    "slow": 1, "typo": 0, "cosmetic": 0, "question": 0,
}


@dataclass
class Signals:
    error_codes: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    money: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    urgency_score: int = 0
    urgency_hits: list[str] = field(default_factory=list)
    word_count: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def extract_signals(text: str) -> Signals:
    text = text or ""
    low = text.lower()
    hits, score = [], 0
    for word, weight in URGENCY.items():
        if word in low:
            hits.append(word)
            score = max(score, weight)
    return Signals(
        error_codes=sorted(set(ERROR_CODE.findall(text)))[:10],
        urls=URL.findall(text)[:5],
        money=MONEY.findall(text)[:5],
        dates=sorted(set(DATE.findall(text)))[:8],
        urgency_score=score,
        urgency_hits=hits,
        word_count=len(text.split()),
    )


def suggested_priority(signals: Signals) -> str:
    return {3: "urgent", 2: "high", 1: "normal", 0: "low"}[signals.urgency_score]
