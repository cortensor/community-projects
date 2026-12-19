"""Workflows: a job type is an ordered list of named steps, each a plain function.

    @workflow("ledger.ingest")
    class Ingest:
        @step(kind="model")
        def read(ctx): ...
        @step
        def commit(ctx): ...

A step's output is committed before the next step starts, so a finished step never runs
again, even after the process is killed. A step may run more than once; its commit
happens once.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from outlast.backoff import Backoff
from outlast.errors import EffectMisuse, Reject
from outlast.hashing import canonical_json
from outlast.store import Job, JobStore, StepRow
from outlast.testing import crash

MODEL_ATTEMPTS = 60
CODE_ATTEMPTS = 5


@dataclass(frozen=True)
class StepSpec:
    name: str
    fn: Callable[[Context], Any]
    kind: str
    max_attempts: int
    on_exhausted: str
    backoff: Backoff | None


@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    steps: tuple[StepSpec, ...]


class Registry:
    def __init__(self) -> None:
        self._workflows: dict[str, WorkflowSpec] = {}

    def add(self, spec: WorkflowSpec) -> None:
        if spec.name in self._workflows:
            raise ValueError(f"workflow '{spec.name}' is already registered")
        self._workflows[spec.name] = spec

    def get(self, name: str) -> WorkflowSpec | None:
        return self._workflows.get(name)

    def names(self) -> list[str]:
        return sorted(self._workflows)

    def largest_backoff_cap(self, default: Backoff) -> float:
        caps = [default.cap]
        for spec in self._workflows.values():
            caps.extend(s.backoff.cap for s in spec.steps if s.backoff is not None)
        return max(caps)


DEFAULT_REGISTRY = Registry()


@dataclass(frozen=True)
class _StepMark:
    kind: str
    max_attempts: int
    on_exhausted: str
    backoff: Backoff | None


def step(
    fn: Callable | None = None,
    *,
    kind: Literal["code", "model"] = "code",
    max_attempts: int | None = None,
    on_exhausted: Literal["dead", "skip"] = "dead",
    backoff: Backoff | None = None,
):
    """Mark a function in a workflow class as a step.

    max_attempts defaults to 60 for kind="model" and 5 for kind="code". An attempt is used
    only when the step is actually tried: time spent stopped, asleep or waiting for a
    person uses none. on_exhausted says what happens when attempts run out: "dead" parks
    the job for an operator; "skip" commits {"skipped": true} and carries on.
    """
    if kind not in ("code", "model"):
        raise ValueError("kind must be 'code' or 'model'")
    if on_exhausted not in ("dead", "skip"):
        raise ValueError("on_exhausted must be 'dead' or 'skip'")
    if max_attempts is None:
        max_attempts = MODEL_ATTEMPTS if kind == "model" else CODE_ATTEMPTS
    if max_attempts < 1:
        raise ValueError("max_attempts must be 1 or more")
    mark = _StepMark(kind, max_attempts, on_exhausted, backoff)

    def apply(f: Callable) -> Callable:
        f.__outlast_step__ = mark  # type: ignore[attr-defined]
        return f

    return apply(fn) if fn is not None else apply


def workflow(name: str, *, registry: Registry | None = None):
    """Register a class's @step functions, in the order they are written, as a job type."""

    def register(cls: type) -> type:
        steps = []
        for attr, value in vars(cls).items():
            fn = value.__func__ if isinstance(value, staticmethod) else value
            mark = getattr(fn, "__outlast_step__", None)
            if mark is not None:
                steps.append(
                    StepSpec(attr, fn, mark.kind, mark.max_attempts, mark.on_exhausted, mark.backoff)
                )
        if not steps:
            raise ValueError(f"workflow '{name}' has no steps")
        (registry or DEFAULT_REGISTRY).add(WorkflowSpec(name, tuple(steps)))
        cls.__outlast_workflow__ = name  # type: ignore[attr-defined]
        return cls

    return register


_MUST_NOT_COMMIT = (
    "a local effect must not commit, roll back or begin a transaction: Outlast commits the "
    "effect together with its receipt and the step. Only run statements on the connection "
    "it is given (`with conn:` commits)."
)
_TRANSACTION_GONE = (
    "a local effect ended the store's transaction. Its write may already be applied without "
    "a receipt, so it is not run again: check the ledger before requeueing this job."
)


def _no_transaction_control(action: int, *_: object) -> int:
    """SQLite authorizer in force while a local effect's fn runs."""
    return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION else sqlite3.SQLITE_OK


class Park(BaseException):
    """Internal signal: the step is waiting for a person. Not an error, and deliberately
    not an Exception, so a step's own `except Exception` cannot swallow it."""

    def __init__(self, digest: str, prompt: dict) -> None:
        super().__init__(digest)
        self.digest = digest
        self.prompt = prompt


def check_event_data(data: Mapping[str, Any]) -> None:
    """The event log holds names, counts, timings and ids, never message text."""
    for name, value in data.items():
        if value is None or isinstance(value, bool | int | float):
            continue
        if isinstance(value, str) and len(value) <= 120:
            continue
        raise ValueError(
            f"event field '{name}' must be a number, a boolean, None or a string of at most "
            "120 characters"
        )


def to_json_value(value: Any, step_name: str) -> Any:
    """Turn a step's return value into plain JSON data, dumping pydantic models."""

    def convert(item: Any) -> Any:
        if hasattr(item, "model_dump") and callable(item.model_dump):
            return item.model_dump(mode="json")
        if isinstance(item, dict):
            return {key: convert(val) for key, val in item.items()}
        if isinstance(item, list | tuple):
            return [convert(val) for val in item]
        return item

    plain = convert(value)
    try:
        canonical_json(plain)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"step '{step_name}' returned a value that is not JSON: {exc}") from exc
    return plain


class Context:
    """What a step function receives."""

    def __init__(
        self, store: JobStore, job: Job, spec: StepSpec, seq: int, row: StepRow
    ) -> None:
        self._store = store
        self._seq = seq
        self.job_key = job.job_key
        self.sender = job.sender
        self.method = job.method
        self.input: dict = job.input
        self.step = spec.name
        self.attempt = row.attempts
        self.validation_failures = row.validation_failures
        self.outputs: Mapping[str, Any] = MappingProxyType(store.outputs(job.job_key))

    def effect(
        self, effect_key: str, fn: Callable[[Any], Any], *, external: bool = False
    ) -> Any:
        """Run a side effect at most once per `effect_key` in this job and return its receipt.

        Local (default): `fn(conn)` writes to this store's own SQLite file. The write, its
        receipt and the step's completion commit in one transaction, so it is applied
        exactly once. `fn` only runs statements: it must not commit, roll back or begin a
        transaction (`with conn:` does), and an attempt to is refused before anything is
        written. Call it last in the step: the store's write lock is held from here until
        the step commits, so a model call after it is refused too.

        external=True: `fn(effect_key)` acts on an outside system. The receipt is stored
        as soon as fn returns. If the process dies between the two, fn runs again:
        at-least-once. Pass `effect_key` to the outside system if it can deduplicate.
        """
        found, receipt = self._store.effect_receipt(self.job_key, effect_key)
        if found:
            return receipt
        if external:
            if self._store.in_tx():
                raise EffectMisuse(
                    "an external effect cannot follow a local effect in the same step"
                )
            receipt = to_json_value(fn(effect_key), self.step)
            with self._store.tx() as conn:
                self._store.effect_record(conn, effect_key, self.job_key, self.step, receipt)
            return receipt
        conn: sqlite3.Connection = self._store.begin()
        found, receipt = self._store.effect_receipt(self.job_key, effect_key)  # again, now under the write lock
        if found:
            return receipt
        conn.set_authorizer(_no_transaction_control)
        try:
            result = fn(conn)
        except BaseException as exc:
            if not conn.in_transaction:
                raise EffectMisuse(_TRANSACTION_GONE) from exc
            if isinstance(exc, sqlite3.DatabaseError) and "not authorized" in str(exc):
                raise EffectMisuse(_MUST_NOT_COMMIT) from exc
            raise
        finally:
            conn.set_authorizer(None)
        if not conn.in_transaction:
            raise EffectMisuse(_TRANSACTION_GONE)
        receipt = to_json_value(None if isinstance(result, sqlite3.Cursor) else result, self.step)
        self._store.effect_record(conn, effect_key, self.job_key, self.step, receipt)
        crash.point("effect.applied")
        return receipt

    def wait_for_approval(self, digest: str, prompt: dict) -> None:
        """Return once a person has approved exactly this digest; until then the job is
        parked, across restarts, for as long as it takes. A denial rejects the job."""
        state = self._store.approval_state(self.job_key, digest)
        if state == "APPROVED":
            return
        if state == "DENIED":
            raise Reject("denied")
        raise Park(digest, prompt)

    def agent_turn(self, agent_factory: Callable[..., Any], message: str, **options: Any):
        """Run one OpenMinion turn, record it, and let its error be classified.

        `agent_factory` is `lambda runtime: Agent(..., runtime=runtime)`: Outlast builds the
        runtime, one at a time, and the turn runs beside other turns. A factory that takes
        nothing works too, and its whole turn then runs alone (see `outlast.agent_turn`)."""
        from outlast.agent_turn import run_turn

        if self._store.in_tx():
            raise EffectMisuse(
                "a model call cannot come after a local effect in the same step: the store's "
                "write lock is held until the step commits. Make the call first, or give the "
                "effect a step of its own."
            )

        return run_turn(self, agent_factory, message, **options)

    def event(self, kind: str, **data: Any) -> None:
        check_event_data(data)
        self._store.record_event(kind, self.job_key, step=self.step, attempt=self.attempt, **data)

    def progress(self, fraction: float, note: str = "") -> None:
        self._store.step_progress(self.job_key, self._seq, fraction)
        if note:
            self.event("progress", note=note)
