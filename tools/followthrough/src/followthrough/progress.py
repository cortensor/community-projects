"""Progress of a model sweep, one counts-only line at a time (no thread title, number, quote or login).

A live sweep of a large repository runs for many minutes. These lines go to standard error, so the digest on
standard output stays clean. `[sweep] progress_every` sets how often a line is printed: 1 = after every reader
turn, 0 = never. "USD" is what the spend ledger books for these turns, reserves of failed turns included.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Mapping
from typing import IO, Any

from followthrough import config
from followthrough.ledger import ALLOW


class Progress:
    """Counts finished reader turns. `turn` is called from several reader threads at once."""

    def __init__(self, every: int, lang: str = config.DEFAULT_LANG, out: IO[str] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if every < 0:
            raise ValueError(f"[sweep] progress_every: {every} is negative")
        self.every, self.lang, self.out, self.clock = every, lang, out, clock
        self.started = clock()
        self.total = 0
        self.counts = {"done": 0, "read": 0, "rejected": 0, "failed": 0}
        self.usd = 0.0
        self._lock = threading.Lock()

    def _say(self, key: str, **fields: Any) -> None:
        if self.every:
            print(config.t(f"progress.{key}", self.lang, **fields), file=self.out or sys.stderr, flush=True)

    def _elapsed(self) -> str:
        minutes, seconds = divmod(int(self.clock() - self.started), 60)
        return f"{minutes}:{seconds:02d}"

    def fetching(self, repo: str) -> None:
        self._say("fetching", repo=repo)

    def fetched(self, threads: int, http: Mapping[str, int]) -> None:
        self._say("fetched", threads=threads, requests=http["requests"], non_get=http["non_get"])

    def plan(self, *, to_read: int, cached: int, decided: int, model: str) -> None:
        self.total = to_read
        self._say("plan", to_read=to_read, cached=cached, decided=decided, model=model)

    def drafts(self, counts: Mapping[str, Any]) -> None:
        """After `--draft`: what was saved, and what the reminder ledger held back as already drafted."""
        ledger = counts["ledger"]
        self._say("drafts", saved=counts["saved"], not_saved=counts["not_saved"],
                  held=sum(n for verdict, n in ledger.items() if verdict not in ALLOW))

    def turn(self, outcome: Any) -> None:
        """One finished turn. A thread that was never started (budget or time limit) is not a turn."""
        if outcome.error == "budget_stopped":
            return
        with self._lock:
            self.counts["done"] += 1
            checked = outcome.checked
            self.counts["failed" if checked is None else "rejected" if checked.rejected else "read"] += 1
            self.usd += outcome.cost.usd if outcome.cost else 0.0
            if self.every and self.counts["done"] % self.every == 0:
                self._say("turn", total=self.total, usd=f"{self.usd:.3f}", elapsed=self._elapsed(), **self.counts)
