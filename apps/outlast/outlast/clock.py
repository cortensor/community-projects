"""Time that tests can speed up.

Every wait and every due time in Outlast goes through a Clock. With speed 1 it is the
wall clock, so a laptop that slept still sees that due times have passed. With a higher
speed, set by OUTLAST_CLOCK_SPEED, a five-minute backoff takes a fraction of a second,
and separate processes that share the speed share the same time line.
"""

from __future__ import annotations

import os
import time

EPOCH0 = 1_700_000_000.0


class Clock:
    def __init__(self, speed: float | None = None) -> None:
        if speed is None:
            speed = float(os.environ.get("OUTLAST_CLOCK_SPEED") or 1.0)
        if speed <= 0:
            raise ValueError("clock speed must be positive")
        self.speed = float(speed)

    def now(self) -> float:
        return EPOCH0 + (time.time() - EPOCH0) * self.speed

    def real(self, seconds: float) -> float:
        """How many real seconds `seconds` of clock time take."""
        return max(0.0, seconds) / self.speed

    def sleep(self, seconds: float) -> None:
        time.sleep(self.real(seconds))
