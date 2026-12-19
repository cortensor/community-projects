"""Coverage of one sweep (ADR 0021): which threads go to the model, in what order, and how many got a decision.

- Threads the rules can decide without a reading are not sent to the model, when `[sweep] skip_model` names
  their kind: "release" (status:awaiting-release with a merged pull request in the latest release) and
  "label" (exactly one status label mapped in `[labels.waiting_on]`, with `label_first` on, ADR 0019).
  The label does not show a date the two sides agreed on, so a labelled thread whose label-only action is in
  `[sweep] read_before` goes to the model after all: a follow-up must not come before a promised date.
  A reading already in the cache is still used for them: it costs nothing and carries the quoted dates.
- The rest go to the model in `[sweep] read_order`: "least_recently_updated" (oldest `updated_at` first,
  because a thread nobody touched is the one whose waiting window runs out) or "snapshot".
- An open pull request whose activity was read ("pr_activity", ADR 0027) is decided by `open_prs.py` and never
  goes to the issue reader; only its last maintainer message may be read, by a separate step (`pr_reading.py`).
- The labels reader (ADR 0028) reads no message: a thread none of the above decides is "not_read".
- `coverage(rows)` counts every open thread once, by what decided it, for `metrics.json` (counts only).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from followthrough import labels, open_prs, rules
from followthrough.agents import NO_MODEL, ReadOutcome
from followthrough.digest import LABELS_READER

RELEASE, LABEL, PR = NO_MODEL
ORDERS = ("least_recently_updated", "snapshot")
PARTS = ("new_readings", "cached_readings", "decided_by_label", "decided_by_release", "decided_by_pr_activity",
         "guard_rejected", "read_failed", "not_reached", "not_read")
COVERED = PARTS[:5]


def without_model(thread: Mapping[str, Any], policy: Mapping[str, Any],
                  release: Mapping[str, Any] | None, now: datetime) -> str | None:
    """RELEASE or LABEL when the rules decide this thread without a reading and `skip_model` allows it."""
    skip = list(policy["sweep"]["skip_model"])
    unknown = [name for name in skip if name not in NO_MODEL]
    if unknown:
        raise ValueError(f"[sweep] skip_model: unknown {unknown}; known {list(NO_MODEL)}")
    read_before = list(policy["sweep"]["read_before"])
    if not set(read_before) <= set(rules.ACTIONS):
        raise ValueError(f"[sweep] read_before: unknown action in {read_before}; known {list(rules.ACTIONS)}")
    if PR in skip and open_prs.applies(thread, policy):
        return PR
    if RELEASE in skip and rules.ready_to_verify(thread, release, policy) is not None:
        return RELEASE
    who = labels.waiting_on(thread, policy)
    if LABEL not in skip or who is None:
        return None
    by_label = labels.decide_by_label(thread, who, None, now, policy, release)
    return None if by_label.action in read_before else LABEL


def read_order(threads: Iterable[Mapping[str, Any]], numbers: Iterable[int], order: str) -> list[int]:
    """`numbers` in the order they go to the model. Ties keep snapshot order."""
    if order not in ORDERS:
        raise ValueError(f"[sweep] read_order: unknown {order!r}; known {list(ORDERS)}")
    wanted = set(numbers)
    picked = [t for t in threads if t["number"] in wanted]
    if order == "least_recently_updated":
        picked.sort(key=lambda t: t["updated_at"])  # ISO 8601 UTC strings sort as times
    return [t["number"] for t in picked]


def split(snapshot: Mapping[str, Any], policy: Mapping[str, Any],
          numbers: Iterable[int], now: datetime) -> tuple[list[int], list[ReadOutcome]]:
    """(numbers for the model in read order, outcomes of the threads decided without it)."""
    release = snapshot.get("latest_release")
    threads = {t["number"]: t for t in snapshot["threads"]}
    to_read: list[int] = []
    skipped: list[ReadOutcome] = []
    for number in numbers:
        source = without_model(threads[number], policy, release, now)
        if source is None:
            to_read.append(number)
        else:
            skipped.append(ReadOutcome(number, source=source))
    return read_order(snapshot["threads"], to_read, policy["sweep"]["read_order"]), skipped


def _part(outcome: Any, decision: Any) -> str:
    """A reading the guard rejected decides nothing (the rules see "unclear"); a label or a release still can."""
    checked = outcome.checked
    if checked is not None and not checked.rejected:
        return "cached_readings" if outcome.source == "cache" else "new_readings"
    if decision is not None and decision.source == LABEL:
        return "decided_by_label"
    if decision is not None and decision.source == PR:
        return "decided_by_pr_activity"
    if decision is not None and decision.reason == rules.FIX_RELEASED:
        return "decided_by_release"
    if checked is not None:
        return "guard_rejected"
    if outcome.source == LABELS_READER:  # ADR 0028: nothing was read, so nothing failed
        return "not_read"
    return "not_reached" if outcome.error == "budget_stopped" else "read_failed"


def coverage(rows: Sequence[tuple[Any, Any]]) -> dict[str, Any]:
    """Share of open threads with a decision, and every part of it by name. Counts only."""
    parts = dict.fromkeys(PARTS, 0)
    for outcome, decision in rows:
        parts[_part(outcome, decision)] += 1
    covered = sum(parts[p] for p in COVERED)
    return {"open_threads": len(rows), "covered": covered,
            "share": round(covered / len(rows), 4) if rows else None, "parts": parts}
