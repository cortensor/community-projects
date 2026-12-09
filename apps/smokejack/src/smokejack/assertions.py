"""Evaluate assertions against a finished step. Assertions read facts, never model prose."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .checks import Assertion
from .telemetry import Event, compare, dig, query_events


@dataclass
class StepOutput:
    """What a step produced, as far as assertions need."""

    exit_code: int | None  # None when the process was killed on timeout
    stdout: str
    stderr: str
    home: Path  # the OPENMINION_HOME the step ran with
    started_at: float
    ended_at: float
    timed_out: bool = False


@dataclass
class AssertionResult:
    ok: bool
    description: str
    observed: str
    why: str = ""


def _text_for(kind: str, out: StepOutput) -> str:
    if kind == "stdout":
        return out.stdout
    if kind == "stderr":
        return out.stderr
    return out.stdout + "\n" + out.stderr


def _event_matches(event: Event, a: Assertion) -> bool:
    return all(compare(dig(event.data, c.field), c.op, c.value) for c in a.where)


def _observed_values(events: list[Event], a: Assertion) -> str:
    if not a.where:
        return ""
    parts = []
    for c in a.where:
        values = []
        for e in events:
            v = dig(e.data, c.field)
            if v not in values:
                values.append(v)
        parts.append(f"{c.field} seen: {values[:6]}")
    return "; ".join(parts)


def evaluate(a: Assertion, out: StepOutput) -> AssertionResult:
    desc = a.describe()
    if a.kind == "exit_code":
        if out.timed_out:
            return AssertionResult(False, desc, "timed out before exit", a.why)
        return AssertionResult(out.exit_code == a.equals, desc, f"exit code {out.exit_code}", a.why)

    if a.kind in ("stdout", "stderr", "output"):
        text = _text_for(a.kind, out)
        ok = True
        notes = []
        if a.matches is not None:
            hit = re.search(a.matches, text, re.MULTILINE) is not None
            ok &= hit
            notes.append("pattern found" if hit else "pattern not found")
        if a.not_matches is not None:
            hit = re.search(a.not_matches, text, re.MULTILINE)
            ok &= hit is None
            notes.append(
                "forbidden pattern absent" if hit is None else f"forbidden pattern found: {hit.group(0)[:80]!r}"
            )
        return AssertionResult(ok, desc, "; ".join(notes), a.why)

    # telemetry
    events = query_events(
        out.home,
        a.event or "",
        session_prefix=a.session_prefix,
        since=out.started_at - 1.0,
        until=out.ended_at + 5.0,
    )
    matching = [e for e in events if _event_matches(e, a)]
    seen = f"{len(matching)} of {len(events)} '{a.event}' events matched"
    values = _observed_values(events, a)
    observed = seen + (f" ({values})" if values else "")
    if not events and not (out.home / ".openminion" / "telemetry" / "telemetry.db").exists():
        observed = "no telemetry database was written; " + observed
    if a.expect == "absent":
        return AssertionResult(len(matching) == 0, desc, observed, a.why)
    return AssertionResult(len(matching) >= a.min_count, desc, observed, a.why)
