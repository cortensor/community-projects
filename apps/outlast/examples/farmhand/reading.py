"""What a staff message says, as data, and the checks code makes on a model's reading of it.

A model turns "12 birds die for pen 3, we use 4 bag feed" into events. Nothing here trusts
that reading: `problems` says whether it can be recorded at all, `ungrounded` names every
number and customer the message does not contain, and `differences` compares two
independent readings field by field.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from outlast.agent_turn import json_candidates

KINDS = ("mortality", "feed", "collection", "sale", "payment")
NUMBER_FIELDS = ("pen", "count", "bags", "crates", "unit_price", "amount")
FIELDS = ("pen", "count", "bags", "crates", "unit_price", "customer", "paid", "amount")
REQUIRED = {
    "mortality": ("pen", "count"),
    "feed": ("bags",),
    "collection": ("crates",),
    "sale": ("crates", "unit_price"),
    "payment": ("customer", "amount"),
}
# The fields each kind of event keeps. Anything else a model adds is dropped.
USED = {
    "mortality": ("pen", "count"),
    "feed": ("bags", "pen"),
    "collection": ("crates", "pen"),
    "sale": ("crates", "unit_price", "customer", "paid"),
    "payment": ("customer", "amount"),
}


class Event(BaseModel):
    kind: Literal["mortality", "feed", "collection", "sale", "payment"]
    pen: int | None = None
    count: int | None = None  # birds that died
    bags: int | None = None  # bags of feed used
    crates: int | None = None  # crates of eggs collected or sold
    unit_price: int | None = None  # naira per crate
    customer: str | None = None
    paid: bool | None = None  # a sale: True when paid, False when on credit
    amount: int | None = None  # naira a customer paid


class ReportDraft(BaseModel):
    """What a report states. The events must be given and nothing may stand beside them, so
    that an object of another kind is refused and not taken for a report that states
    nothing. OpenMinion's answer envelope is such an object."""

    model_config = ConfigDict(extra="forbid")

    events: list[Event]


def canonical(event: Event) -> Event:
    """The event with only the fields its kind keeps. A sale with no word on payment is paid."""
    kept: dict[str, Any] = {name: getattr(event, name) for name in USED[event.kind]}
    if isinstance(kept.get("customer"), str):
        kept["customer"] = " ".join(kept["customer"].split()) or None
    if event.kind == "sale" and kept.get("paid") is None:
        kept["paid"] = True
    return Event(kind=event.kind, **kept)


def tidy(draft: ReportDraft) -> ReportDraft:
    return ReportDraft(events=[canonical(event) for event in draft.events])


def read_draft(text: str) -> ReportDraft:
    """A reading from a reply that is not typed, or that the typed agent refused: the first
    list of events in it, bare or under "events", inside other text or inside OpenMinion's
    answer envelope. What else a model wrote beside the events is dropped.

    Raises ValueError when the reply holds no list of events.
    """
    problem: ValueError | None = None
    for data in json_candidates(text):
        events = data.get("events") if isinstance(data, dict) else data
        if not isinstance(events, list):
            continue
        try:
            return tidy(ReportDraft(events=events))
        except ValueError as exc:
            problem = problem or exc
    raise ValueError(str(problem) if problem else "the reply holds no list of events")


def problems(draft: ReportDraft) -> list[str]:
    """Why this reading cannot be recorded as it stands: a missing field, or a number that
    is not more than zero. Empty when every event is complete."""
    found = []
    for event in draft.events:
        for name in REQUIRED[event.kind]:
            value = getattr(event, name)
            if value is None or (isinstance(value, str) and not value.strip()):
                found.append(f"{event.kind} needs {name}")
        for name in NUMBER_FIELDS:
            value = getattr(event, name)
            if value is not None and value <= 0:
                found.append(f"{event.kind} {name} must be more than 0")
    return found


# ---- numbers in a message -------------------------------------------------------------

_NUMERAL = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?:\s?([kKmM])\b)?")
_UNITS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_TENS = {
    word: (index + 2) * 10
    for index, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())
}
_A_THING = re.compile(r"\b(?:a|an)\s+(?:crate|bag|bird|fowl|hen|layer|tray|carton)s?\b", re.I)
_SCALE = {"k": 1_000, "m": 1_000_000}


def _numerals(text: str) -> set[int]:
    found = set()
    for whole, fraction, suffix in _NUMERAL.findall(text):
        whole = whole.replace(",", "")
        if suffix:
            scale = _SCALE[suffix.lower()]
            digits = len(str(scale)) - 1
            found.add(int(whole) * scale + int((fraction or "").ljust(digits, "0")[:digits]))
        elif not fraction:
            found.add(int(whole))  # "4.5" with no k or m is not a whole number: left out
    return found


def _number_words(text: str) -> set[int]:
    """Numbers written as words: "two", "twenty five", "two hundred and fifty", "four thousand
    eight hundred". Two unit words in a row are two numbers."""
    found: set[int] = set()
    thousands, group, last = 0, None, None

    def close() -> None:
        nonlocal thousands, group, last
        if group is not None or thousands:
            found.add(thousands + (group or 0))
        thousands, group, last = 0, None, None

    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _UNITS or word in _TENS:
            value = _UNITS.get(word, _TENS.get(word))
            joins = last in ("hundred", "and", "thousand") or (last == "tens" and word in _UNITS)
            if not joins:
                close()
            group = (group or 0) + value
            last = "unit" if word in _UNITS else "tens"
        elif word == "hundred":
            group = (group if group is not None and last == "unit" else 1) * 100
            last = "hundred"
        elif word == "thousand":
            thousands += (group if group is not None else 1) * 1000
            group, last = None, "thousand"
        elif word == "and" and last in ("hundred", "thousand"):
            last = "and"
        else:
            close()
    close()
    return found


def numbers_in(text: str) -> set[int]:
    """Every whole number a message contains: digits ("4800", "4,800", "4.9k", "50k",
    "N4800"), number words, and "a crate" or "a bag" as 1."""
    found = _numerals(text) | _number_words(text)
    if _A_THING.search(text):
        found.add(1)
    return found


def _squash(text: str) -> str:
    return " ".join(text.lower().split())


def ungrounded(draft: ReportDraft, text: str) -> list[str]:
    """Every number and customer in the reading that the message does not contain."""
    seen, lower = numbers_in(text), _squash(text)
    found = []
    for event in draft.events:
        for name in NUMBER_FIELDS:
            value = getattr(event, name)
            if value is not None and value not in seen:
                found.append(f"{event.kind} {name} {value} is not in the message")
        if event.customer and _squash(event.customer) not in lower:
            found.append(f"{event.kind} customer '{event.customer}' is not in the message")
    return found


# ---- two readings ---------------------------------------------------------------------


def _order(event: Event) -> tuple:
    return (event.kind, *(str(getattr(event, name) or "") for name in FIELDS))


def _same(name: str, a: Any, b: Any) -> bool:
    if name == "customer" and isinstance(a, str) and isinstance(b, str):
        return _squash(a) == _squash(b)
    return a == b


def differences(first: ReportDraft, second: ReportDraft) -> list[str]:
    """Where two readings of one message disagree, field by field. Empty when they agree.
    The order of events does not matter."""
    a = sorted((canonical(e) for e in first.events), key=_order)
    b = sorted((canonical(e) for e in second.events), key=_order)
    kinds_a, kinds_b = sorted(e.kind for e in a), sorted(e.kind for e in b)
    if kinds_a != kinds_b:
        plural = "" if len(a) == 1 else "s"
        return [
            f"first reading has {len(a)} event{plural} ({', '.join(kinds_a)}), "
            f"second has {len(b)} ({', '.join(kinds_b)})"
        ]
    found = []
    for one, two in zip(a, b, strict=True):
        for name in FIELDS:
            left, right = getattr(one, name), getattr(two, name)
            if not _same(name, left, right):
                found.append(f"{one.kind} {name}: first reading {left}, second reading {right}")
    return found


# ---- words for people -----------------------------------------------------------------


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def naira(amount: int) -> str:
    return f"₦{amount:,}"


def describe(event: Event) -> str:
    """One line a person can check against what they wrote."""
    where = f" in pen {event.pen}" if event.pen is not None else ""
    if event.kind == "mortality":
        return f"{_count(event.count, 'bird')} died{where}"
    if event.kind == "feed":
        return f"{_count(event.bags, 'bag')} of feed used{where}"
    if event.kind == "collection":
        return f"{_count(event.crates, 'crate')} collected{where}"
    if event.kind == "sale":
        buyer = f" to {event.customer}" if event.customer else ""
        how = "on credit" if event.paid is False else "paid"
        total = naira(event.crates * event.unit_price)
        return f"{_count(event.crates, 'crate')} sold{buyer} at {naira(event.unit_price)} = {total}, {how}"
    return f"{event.customer} paid {naira(event.amount)}"


def load_fixtures() -> list[dict]:
    """The 30 synthetic staff messages with the events each one states. Written for this
    project in English and Nigerian Pidgin; none is a real farm's message."""
    return json.loads((Path(__file__).parent / "fixtures.json").read_text())
