"""Names shared by both sides of the wire. No transport imports here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

SUBMIT = "outlast.submit"
STATUS = "outlast.status"
CANCEL = "outlast.cancel"
WATCH = "outlast.watch"


class Unreachable(Exception):
    """No answer came back from the worker: connection refused, timed out, dropped, or an
    error page from something in between. The request may or may not have arrived."""


class WatchFailed(Exception):
    """The live view could not be opened. Status polling carries on regardless."""


@dataclass(frozen=True)
class WatchView:
    done: bool
    failed: bool
    step: str
    progress: float
    reply: dict | None


class Client(Protocol):
    """What the deliverer needs from a transport."""

    def call(self, method: str, a2a_key: str, params: dict) -> dict: ...

    def watch_start(self, a2a_key: str, params: dict) -> str: ...

    def watch_poll(self, task_id: str) -> WatchView: ...
