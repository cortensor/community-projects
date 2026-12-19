"""Crash points: named places where a test can make the process die with SIGKILL.

In normal operation `point()` does nothing. A test sets OUTLAST_CRASH_AT=<name> (and
optionally OUTLAST_CRASH_HIT=<n>, to die on the n-th time the point is reached) in the
child's environment. Death is by SIGKILL, so no cleanup code runs: that is the point.
"""

from __future__ import annotations

import os
import signal
import threading

POINTS = (
    "step.started",
    "step.fn_returned",
    "effect.applied",
    "step.before_commit",
    "job.before_final",
    "step.committed",
)
DELIVERER_POINTS = (
    "deliver.before_submit",
    "deliver.after_submit",
    "deliver.after_status",
    "deliver.after_callback",
)

_hits: dict[str, int] = {}
_lock = threading.Lock()


def point(name: str) -> None:
    target = os.environ.get("OUTLAST_CRASH_AT")
    if target != name:
        return
    with _lock:
        _hits[name] = _hits.get(name, 0) + 1
        hit = _hits[name]
    if hit >= int(os.environ.get("OUTLAST_CRASH_HIT") or 1):
        os.kill(os.getpid(), signal.SIGKILL)
