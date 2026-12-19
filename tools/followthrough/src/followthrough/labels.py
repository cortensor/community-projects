"""Maintainers' status labels first (ADR 0019): who waits on whom, before the reader's answer.

A thread with exactly one status label that `[labels.waiting_on]` maps takes `waiting_on` from it,
when `[labels] label_first` is on. The rules still need a moment to count the window from: a reading
that passed the quote guard and points the same way keeps its quotes and dates; otherwise the newest
post from the other side is used, read from the snapshot, never from the model. Decisions made here
carry `source = "label"`. `followthrough agree` never calls this module: it measures the reader blind.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

from followthrough.rules import Decision, decide
from followthrough.state import Role, ThreadState, posts

SOURCE = "label"
# waiting_on from the label -> who made the request that is still open
ASKED_BY: dict[str, Role] = {"contributor": "maintainer", "maintainer": "contributor"}


def from_labels(names: Iterable[str], mapping: Mapping[str, str], prefix: str) -> str | None:
    """The mapped value of the only status label, or None (no status label, two of them, or unmapped)."""
    status = [name for name in names if name.startswith(prefix)]
    return mapping.get(status[0]) if len(status) == 1 else None


def waiting_on(thread: Mapping[str, Any], policy: Mapping[str, Any]) -> str | None:
    cfg = policy["labels"]
    if not cfg.get("label_first", False):
        return None
    return from_labels(thread.get("labels", []), cfg["waiting_on"], cfg["status_prefix"])


def state_for(thread: Mapping[str, Any], who: str, reading: ThreadState | None) -> ThreadState:
    """The state the rules act on when the label says `who` is waited on."""
    asked_by = ASKED_BY.get(who)
    if reading is not None and reading.open_request_by == asked_by:
        return reading.model_copy(update={"waiting_on": who})
    asker = [p for p in posts(thread) if asked_by is not None and p.maintainer == (asked_by == "maintainer")]
    newest = max((p.created_at for p in asker), default=None)
    return ThreadState(number=thread["number"], kind=reading.kind if reading else "other", waiting_on=who,
                       open_request_by=asked_by if newest else None, open_request_at=newest, confidence=1.0)


def decide_by_label(thread: Mapping[str, Any], who: str, reading: ThreadState | None, now: datetime,
                    policy: Mapping[str, Any], release: Mapping[str, Any] | None) -> Decision:
    return replace(decide(state_for(thread, who, reading), thread, now, policy, release), source=SOURCE,
                   waiting_on=who)
