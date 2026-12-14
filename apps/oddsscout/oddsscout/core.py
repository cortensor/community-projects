"""Deterministic core: odds math, filtering, ranking, dedup ledger.

No model involvement here on purpose: probabilities and money math must be
exact and reproducible. The model only extracts fields from unstructured
text and explains results that this module computed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Contest:
    name: str
    entry_fee_usd: float
    prize_pool_usd: float
    paid_places: int
    participants: int
    deadline_days: int | None = None  # days from today; None = unknown

    @property
    def win_probability(self) -> float:
        if self.participants <= 0:
            return 0.0
        return min(self.paid_places / self.participants, 1.0)

    @property
    def expected_value_usd(self) -> float:
        """Rough EV assuming the pool is split evenly across paid places."""
        if self.paid_places <= 0:
            return -self.entry_fee_usd
        per_place = self.prize_pool_usd / self.paid_places
        return self.win_probability * per_place - self.entry_fee_usd


def filter_contests(
    contests: list[Contest],
    *,
    free_only: bool = True,
    min_win_probability: float = 0.0,
    entered_names: set[str] | None = None,
) -> tuple[list[Contest], list[tuple[Contest, str]]]:
    """Return (kept, [(dropped, reason), ...])."""
    entered = {n.strip().lower() for n in (entered_names or set())}
    kept: list[Contest] = []
    dropped: list[tuple[Contest, str]] = []
    for c in contests:
        if free_only and c.entry_fee_usd > 0:
            dropped.append((c, f"paid entry (${c.entry_fee_usd:g})"))
        elif c.deadline_days is not None and c.deadline_days < 0:
            dropped.append((c, "already closed"))
        elif c.name.strip().lower() in entered:
            dropped.append((c, "already entered (dedup)"))
        elif c.win_probability < min_win_probability:
            dropped.append(
                (c, f"win odds {c.win_probability:.4%} below threshold")
            )
        else:
            kept.append(c)
    return kept, dropped


def rank_contests(contests: list[Contest]) -> list[Contest]:
    """Rank by win probability, then expected value."""
    return sorted(
        contests,
        key=lambda c: (c.win_probability, c.expected_value_usd),
        reverse=True,
    )


class EnteredLedger:
    """JSON file remembering contests already entered (cross-run dedup)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._names: list[str] = []
        if self.path.exists():
            self._names = json.loads(self.path.read_text()).get("entered", [])

    @property
    def names(self) -> set[str]:
        return set(self._names)

    def mark_entered(self, name: str) -> bool:
        """Record an entry. Returns False if it was already recorded."""
        if name.strip().lower() in {n.strip().lower() for n in self._names}:
            return False
        self._names.append(name)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"entered": self._names}, indent=2))
        return True


def contest_to_dict(c: Contest) -> dict:
    d = asdict(c)
    d["win_probability"] = c.win_probability
    d["win_percent"] = round(c.win_probability * 100, 4)
    d["expected_value_usd"] = round(c.expected_value_usd, 4)
    return d
