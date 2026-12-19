"""Outlast's exceptions and the rule that sorts any step failure into one of five kinds."""

from __future__ import annotations

import re
import sqlite3
from typing import Literal

Kind = Literal["reject", "transient", "validation", "fatal", "other"]

_TRANSIENT_NAMES = {"ProviderError", "TurnTimeoutError"}
_VALIDATION_NAMES = {"AgentOutputValidationError"}

# Statuses with which a provider refuses the request itself (too large, malformed, no such
# model): the same request sent again gets the same answer. OpenMinion 0.1.27 reports every
# status but 401, 403, 408, 429 and 504 as code PROVIDER_ERROR, with the status in the text.
_REFUSED_FOR_GOOD = frozenset({400, 404, 405, 413, 414, 415, 422})
_HTTP_STATUS = re.compile(r"request failed with HTTP (\d{3})\b")


class Reject(Exception):
    """Raised by a step: the input is invalid and the job must end as REJECTED."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Transient(Exception):
    """Raised by a step: this attempt failed for a passing reason; try again later."""


class OutputInvalid(Exception):
    """A model reply that could not be read as the expected output."""


class OutlastError(Exception):
    pass


class Fatal(OutlastError):
    """A step failed in a way no retry can fix, or that a retry would make worse. The job
    goes DEAD at once and waits for a person."""


class EffectMisuse(Fatal):
    """A step used `ctx.effect` in a way that would break its exactly-once promise."""


class InputConflict(OutlastError):
    """The job key is already held with different input or by a different sender."""


class InputTooLarge(OutlastError):
    pass


class WorkerAlreadyRunning(OutlastError):
    """Another worker process holds the lock on this job store."""


class InvalidTransition(OutlastError):
    pass


class UnknownJob(OutlastError):
    pass


def _refused_for_good(exc: BaseException) -> bool:
    """True for a provider error that says the request itself was refused."""
    if getattr(exc, "code", None) != "PROVIDER_ERROR":
        return False
    status = _HTTP_STATUS.search(str(exc))
    return status is not None and int(status.group(1)) in _REFUSED_FOR_GOOD


def classify(exc: BaseException) -> Kind:
    """Sort a step failure.

    OpenMinion's error classes are matched by name anywhere in the class hierarchy, so
    this module does not import OpenMinion. A test pins the names against the real classes.
    """
    if isinstance(exc, Reject):
        return "reject"
    if isinstance(exc, Fatal):
        return "fatal"
    names = {cls.__name__ for cls in type(exc).__mro__}
    if isinstance(exc, OutputInvalid) or names & _VALIDATION_NAMES:
        return "validation"
    if names & _TRANSIENT_NAMES and _refused_for_good(exc):
        return "fatal"
    passing = (Transient, ConnectionError, TimeoutError, sqlite3.OperationalError)
    if isinstance(exc, passing) or names & _TRANSIENT_NAMES:
        return "transient"
    return "other"
