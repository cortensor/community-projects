"""Checks the model's brief against the facts the tools returned.

A small local model can invent a number or slip into advice. Two deterministic checks catch that:
  1. every figure in the brief must appear in the tool output;
  2. the brief must not tell the reader to buy, sell or hold, or call a token safe.
If a brief fails, the agent gets one correction turn in the same session. If it still fails,
the app prints a plain template brief built from the same facts and says so.
"""

from __future__ import annotations

import re

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ADVICE = re.compile(
    r"\b(you should (buy|sell|hold|invest)|i recommend|safe to (buy|invest)|is safe\b|are safe\b|guaranteed|"
    r"financial advice (says|is)|will (go up|moon|pump)|good investment|buy now|sell now)\b",
    re.IGNORECASE,
)


_SAFE = re.compile(r"\b(safe|secure|legit|legitimate|trustworthy|risk-free)\b", re.IGNORECASE)
# "not flagged as unsafe", "neither is unsafe", "no risk": a double negative that vouches for the token.
_NOT_UNSAFE = re.compile(r"\b(not|never|no|neither|none|nothing|nor|isn't|aren't|wasn't)\b[^.;:]{0,40}?\b(unsafe|risky|dangerous|scam|risks?)\b", re.IGNORECASE)


_NEGATION = re.compile(r"\b(not|never|no|isn't|aren't|cannot|can't|nor|without)\b", re.IGNORECASE)


def _calls_it_safe(text: str) -> bool:
    """True when the text calls something safe, unless a negation sits right before the word."""
    for m in _SAFE.finditer(text):
        before = text[max(0, m.start() - 25) : m.start()]
        if not _NEGATION.search(before):
            return True
    return False


def numbers(text: str) -> set[float]:
    out: set[float] = set()
    for m in _NUM.findall(text):
        try:
            out.add(round(float(m.replace(",", "")), 6))
        except ValueError:
            pass
    return out


def check(brief_text: str, facts_text: str, must_name: list[str] | None = None, unchecked: int = 0) -> list[str]:
    """Return a list of problems; empty means the brief is grounded.

    must_name: symbols of tokens with warnings; the brief has to mention each one.
    unchecked: how many addresses could not be checked; the brief has to say so.
    """
    problems: list[str] = []
    low = brief_text.lower()
    missing = [s for s in (must_name or []) if s.lower() not in low]
    if missing:
        problems.append("it does not mention " + ", ".join(missing) + ", which has warnings")
    if unchecked and not re.search(r"not checked|unchecked|could not|couldn't|no market data|not found|no data", low):
        problems.append("it does not say that some addresses could not be checked")
    allowed = numbers(facts_text)
    stray = sorted(n for n in numbers(brief_text) if n >= 10 and n not in allowed)
    if stray:
        shown = ", ".join(f"{n:g}" for n in stray[:5])
        problems.append(f"these figures are not in the tool results: {shown}")
    adv = _ADVICE.search(brief_text)
    if adv:
        problems.append(f"it contains advice or a safety guarantee ('{adv.group(0)}')")
    elif _calls_it_safe(brief_text):
        problems.append("it calls a token safe; say what the data shows instead")
    elif _NOT_UNSAFE.search(brief_text):
        problems.append("it says a token is not unsafe, which vouches for it; say what the data shows instead")
    return problems
