"""Exponential backoff with full jitter."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Backoff:
    base: float = 5.0
    cap: float = 300.0

    def delay(self, failures: int, rng: random.Random) -> float:
        """Seconds to wait after the `failures`-th failure in a row (1 or more)."""
        if failures < 1:
            raise ValueError("failures must be 1 or more")
        ceiling = min(self.cap, self.base * 2 ** min(failures - 1, 60))
        return rng.uniform(0.0, ceiling)
