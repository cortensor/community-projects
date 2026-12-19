"""A provider's request allowance, kept in a file that every run against the account shares.

A provider that allows so many requests in a rolling window refuses the rest with 429.
Cortensor's Portal, on its free plan, allows 100 in any 2 hours and 1,000 in any 7 days,
and counts the requests that fail. A measurement that runs into that measures the
allowance, not the provider. `Quota` remembers when each request was sent and says how
long to wait until the next ones fit, so a run can pace itself and never be refused.

The record is one line per request ("r <time>") and one per hold the provider asked for
("h <until>"), appended to a file. Runs that share the file share the allowance.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

NAP = 30.0  # the longest single sleep: a hold, or another run's requests, are seen in time


class QuotaSpent(Exception):
    """The allowance has no room for longer than the caller is willing to wait."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"the provider's request allowance has no room for {seconds / 3600:.1f} hours")
        self.seconds = seconds


def _span(seconds: float) -> str:
    for size, name in ((86400.0, "day"), (3600.0, "hour"), (60.0, "minute")):
        if seconds >= size and seconds % size == 0:
            count = int(seconds // size)
            return f"{count} {name}{'' if count == 1 else 's'}"
    return f"{seconds:g} seconds"


def waited_words(seconds: float) -> str:
    """A length of waiting, in the unit a reader would use."""
    if seconds >= 3600:
        return f"{seconds / 3600:.1f} hours"
    count, name = (round(seconds / 60), "minute") if seconds >= 60 else (max(1, round(seconds)), "second")
    return f"{count} {name}{'' if count == 1 else 's'}"


class Quota:
    def __init__(self, path: str | Path, limits: tuple[tuple[int, float], ...], *,
                 now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> None:
        """`limits` are (requests, seconds) pairs: that many requests in any window of that
        length. Every pair must have room before a request is sent."""
        if not limits:
            raise ValueError("an allowance needs at least one (requests, seconds) pair")
        self.path = Path(path)
        self.limits = tuple((int(count), float(seconds)) for count, seconds in limits)
        self.waited = 0.0  # seconds this object has slept in wait()
        self._now, self._sleep = now, sleep
        self.path.parent.mkdir(parents=True, exist_ok=True)

    # ---- the record ----------------------------------------------------------------------

    def _add(self, kind: str, value: float) -> None:
        with self.path.open("a") as log:  # one short line: appended whole
            log.write(f"{kind} {value:.3f}\n")

    def note(self) -> None:
        """A request is being sent now."""
        self._add("r", self._now())

    def hold(self, seconds: float) -> None:
        """The provider refused a request: send nothing for `seconds`."""
        self._add("h", self._now() + max(0.0, seconds))

    def _read(self) -> tuple[list[float], float]:
        """The times of the requests on record, oldest first, and the end of the latest hold."""
        sent, held = [], 0.0
        try:
            text = self.path.read_text()
        except FileNotFoundError:
            return [], 0.0
        whole = text[: text.rfind("\n") + 1]  # a last line without its newline was torn by a kill
        for line in whole.splitlines():
            kind, _, value = line.partition(" ")
            try:
                number = float(value)
            except ValueError:
                continue
            if kind == "r":
                sent.append(number)
            elif kind == "h":
                held = max(held, number)
        return sorted(sent), held

    def used(self, seconds: float) -> int:
        """How many requests were sent in the last `seconds`."""
        since = self._now() - seconds
        return sum(at > since for at in self._read()[0])

    # ---- waiting -------------------------------------------------------------------------

    def wait_seconds(self, need: int = 1) -> float:
        """How long until `need` more requests fit in every window. 0 when they fit now."""
        now = self._now()
        sent, held = self._read()
        wait = max(0.0, held - now)
        for count, seconds in self.limits:
            if need > count:
                raise ValueError(f"{need} requests can never fit in an allowance of {count}")
            inside = [at for at in sent if at > now - seconds]
            over = len(inside) + need - count
            if over > 0:  # the `over` oldest must leave the window first
                wait = max(wait, inside[over - 1] + seconds - now)
        return wait

    def wait(self, need: int = 1, *, patience: float | None = None) -> float:
        """Sleep until `need` more requests fit, and return the seconds slept.

        With `patience`, a wait longer than that many seconds is not slept: QuotaSpent is
        raised at once, so a run can stop and be continued another day."""
        began = self._now()
        while (left := self.wait_seconds(need)) > 0:
            if patience is not None and left > patience:
                raise QuotaSpent(left)
            self._sleep(min(left, NAP))
        slept = self._now() - began
        self.waited += slept
        return slept

    def words(self) -> str:
        first, *rest = (f"{count} requests in any {_span(seconds)}" if index == 0 else f"{count} in any {_span(seconds)}"
                        for index, (count, seconds) in enumerate(self.limits))
        return " and ".join([first, *rest])
