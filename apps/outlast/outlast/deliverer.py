"""The deliverer: gets every outbox row to the worker and follows it to its end.

It has no deadline. It keeps trying to reach the worker for as long as it takes, backing
off between tries, and all of its progress is in the outbox, so a restart loses nothing.

Keys on the wire carry an attempt number, because the transport caches a failed call
under its key for good:

    submit  "<job_key>~s<n>"     cancel  "<job_key>~c<n>"     status  "<job_key>~q<random>"

`n` goes up only when an answer came back that was not a usable job state. When no answer
came back at all, the same `n` is sent again, so the transport replays the first attempt's
stored or in-progress result instead of running the handler twice. Either way the worker's
store accepts a job key once, so a repeated submit can never create a second job.
"""

from __future__ import annotations

import json
import logging
import random
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from outlast.backoff import Backoff
from outlast.outbox import (
    ACCEPTED,
    CANCELLED,
    CONFLICT,
    DEAD,
    DONE,
    MISSING,
    PARKED,
    QUEUED,
    REJECTED,
    SETTLED,
    Outbox,
    OutboxRow,
)
from outlast.protocol import CANCEL, STATUS, SUBMIT, Client, Unreachable, WatchFailed
from outlast.redact import scrub
from outlast.testing import crash

log = logging.getLogger("outlast.deliverer")

# worker job state -> outbox state
_MAP = {
    "ACCEPTED": ACCEPTED, "RUNNING": ACCEPTED, "RETRY_WAIT": ACCEPTED,
    "WAITING_APPROVAL": PARKED, "DEAD": DEAD,
    "DONE": DONE, "REJECTED": REJECTED, "CANCELLED": CANCELLED,
}


@dataclass(frozen=True)
class Outcome:
    state: str
    result: Any
    error: dict | None


class Deliverer:
    def __init__(
        self,
        outbox: Outbox,
        client: Client,
        *,
        on_final: Callable[[str, Outcome], None] | None = None,
        on_attention: Callable[[str, str], None] | None = None,
        on_unreachable: Callable[[float], None] | None = None,
        on_progress: Callable[[str, str, float], None] | None = None,
        live_view: bool = False,
        poll_backoff: Backoff | None = None,
        slow_poll: float = 600.0,
        unreachable_after: float = 7200.0,
        watch_give_up: float = 180.0,
        tick_interval: float = 0.5,
        seed: int | None = None,
    ) -> None:
        """Callbacks are at-least-once: each is called, then marked; a crash between the
        two calls it again. tick_interval is in real seconds; the rest on the outbox clock."""
        speaks_as = getattr(client, "from_agent", None)
        if speaks_as is not None and speaks_as != outbox.sender:
            raise ValueError(
                f"the client speaks as '{speaks_as}' but the outbox belongs to '{outbox.sender}': "
                "the worker would file every job under the other name and each would end as a conflict"
            )
        self.outbox = outbox
        self.client = client
        self.on_final = on_final
        self.on_attention = on_attention
        self.on_unreachable = on_unreachable
        self.on_progress = on_progress
        self.live_view = live_view
        self.poll_backoff = poll_backoff or Backoff(5.0, 300.0)
        self.slow_poll = slow_poll
        self.unreachable_after = unreachable_after
        self.watch_give_up = watch_give_up
        self.tick_interval = tick_interval
        self._rng = random.Random(seed)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._view_thread: threading.Thread | None = None
        self._view_box: dict[str, tuple[str, Any]] = {}

    # ---- lifecycle -----------------------------------------------------------------------

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="outlast-deliverer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10.0)
            self._thread = None

    def run_forever(self) -> None:
        import signal

        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: self._stop.set())
        self._loop()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("deliverer tick failed")
            self._stop.wait(self.tick_interval)

    def tick(self) -> int:
        """Handle every row that is due, once, then fire any callbacks owed.

        Each row is read again just before it is handled: the application may have cancelled
        it since the list was made. The first answer that never comes ends the tick, since
        the link is down for the other rows as well and each would wait out its own timeout."""
        rows = self.outbox.due(far_future=self._far_future())
        for listed in rows:
            if self._stop.is_set():
                break
            row = self.outbox.get(listed.job_key)
            if row is None or row.next_at is None or row.state in SETTLED:
                continue
            try:
                self._handle(row)
            except Unreachable as exc:
                self._no_answer(row, scrub(f"unreachable: {exc}")[:200])
                break
            except Exception as exc:
                log.exception("row %s: unexpected failure", row.job_key)
                self._no_answer(row, f"internal: {type(exc).__name__}"[:200], count_outage=False)
        if self.live_view:
            self._watch_pass()
        self._fire_callbacks()
        return len(rows)

    def _far_future(self) -> float:
        return 2 * max(self.poll_backoff.cap, self.slow_poll) + 60.0

    # ---- one row -------------------------------------------------------------------------

    def _ref(self, row: OutboxRow) -> dict:
        return {"job_key": row.job_key, "input_sha256": row.input_sha256}

    def _status(self, row: OutboxRow) -> dict:
        return self.client.call(STATUS, f"{row.job_key}~q{uuid.uuid4().hex}", self._ref(row))

    def _handle(self, row: OutboxRow) -> None:
        if row.state == QUEUED:
            if row.cancel_requested and not row.sent:
                self.outbox.update(row.job_key, state=CANCELLED, next_at=None, input_json=None)
                return
            crash.point("deliver.before_submit")
            if not self.outbox.take_for_submit(row.job_key):
                return  # cancelled since this tick read it
            reply = self.client.call(
                SUBMIT,
                f"{row.job_key}~s{row.submit_n}",
                {"job_key": row.job_key, "method": row.method, "input": row.input,
                 "input_sha256": row.input_sha256},
            )
            crash.point("deliver.after_submit")
            self._apply(row, reply, "submit")
        elif row.cancel_requested:
            reply = self.client.call(CANCEL, f"{row.job_key}~c{row.cancel_n}", self._ref(row))
            self._apply(row, reply, "cancel")
        else:
            reply = self._status(row)
            crash.point("deliver.after_status")
            self._apply(row, reply, "status")

    def _apply(self, row: OutboxRow, reply: dict, source: str) -> None:
        state = reply.get("state")
        if state == "ERROR":
            if source == "submit" and reply.get("retryable") is False:
                # The worker stored nothing, so this copy of the input is the only one: keep it.
                error = {"type": str(reply.get("error_type")), "by": "worker"}
                self._settle(row, REJECTED, error=error, keep_input=True)
                self._answered()
                return
            self._bad_answer(row, source, str(reply.get("error_type")))
            return
        if state == "A2A_KEY_CONFLICT":
            # The transport says this key was used with other arguments. Ask the store.
            check = self._status(row)
            if check.get("state") == "UNKNOWN":
                self._bad_answer(row, source, "A2A_KEY_CONFLICT")
            elif check.get("state") in ("ERROR", "A2A_KEY_CONFLICT"):
                self._bad_answer(row, source, str(check.get("error_type") or "A2A_KEY_CONFLICT"))
            else:
                self._bump(row, source)
                self._apply(self.outbox.get(row.job_key) or row, check, "status")
            return
        self._answered()
        if state == "UNKNOWN":
            if row.state == QUEUED:
                self._bad_answer(row, source, "UNKNOWN")  # ask again with the next attempt number
            else:
                # The worker had accepted this job and no longer knows it (its store was
                # lost). The text is gone from here too, so an operator must act.
                self.outbox.update(row.job_key, state=MISSING, worker_state="UNKNOWN",
                                   next_at=self.outbox.clock.now() + self.slow_poll,
                                   watch_task=None, polls=0, failures=0)
            return
        mismatch = (
            reply.get("job_key") != row.job_key
            or reply.get("input_sha256") != row.input_sha256
            or reply.get("sender") != self.outbox.sender
        )
        if state == "CONFLICT" or mismatch:
            self._settle(row, CONFLICT)
            return
        mapped = _MAP.get(str(state))
        if mapped is None:
            self._bad_answer(row, source, f"unknown state {state!r}"[:80])
            return
        if mapped in (DONE, REJECTED, CANCELLED):
            self._settle(row, mapped, result=reply.get("result"), error=reply.get("error"),
                         worker_state=str(state))
            return
        moved = (
            mapped != row.state
            or state != row.worker_state
            or reply.get("cursor") != row.cursor
        )
        polls = 0 if moved else row.polls + 1
        now = self.outbox.clock.now()
        if mapped in (PARKED, DEAD):
            delay = self.slow_poll
        else:
            delay = self.poll_backoff.delay(polls + 1, self._rng)
        fields: dict[str, Any] = {
            "state": mapped, "worker_state": str(state), "cursor": reply.get("cursor"),
            "step": reply.get("step"), "progress": reply.get("fraction"),
            "error_json": json.dumps(reply["error"]) if reply.get("error") is not None else None,
            "polls": polls, "failures": 0, "last_error": None, "next_at": now + delay,
            "input_json": None,  # accepted: the text is not kept on this machine any longer
        }
        if mapped not in (PARKED, DEAD, MISSING):
            fields["attention_notified"] = None  # so parking or dying again is reported again
        self.outbox.update(row.job_key, **fields)
        if reply.get("step") and (reply.get("step"), reply.get("fraction")) != (row.step, row.progress):
            self._tell_progress(row.job_key, reply["step"], reply.get("fraction"))
        if (self.live_view and state == "RUNNING" and row.watch_task is None
                and reply.get("watch_end") != "superseded"):
            self._open_watch(row)

    def _settle(self, row: OutboxRow, state: str, *, result: Any = None, error: Any = None,
                worker_state: str | None = None, keep_input: bool = False) -> None:
        fields: dict[str, Any] = {
            "state": state, "worker_state": worker_state or row.worker_state, "next_at": None,
            "result_json": json.dumps(result) if result is not None else None,
            "error_json": json.dumps(error) if error is not None else None,
            "watch_task": None, "last_error": None, "failures": 0,
        }
        if not keep_input:
            fields["input_json"] = None
        self.outbox.update(row.job_key, **fields)

    # ---- the live view ------------------------------------------------------------------
    # Display and early news only. Status polling keeps its own schedule whether or not a
    # watch is open, and anything odd about a watch simply drops it.
    #
    # The view's network calls run on a helper thread. OpenMinion's job_status has a fixed
    # 30 s HTTP timeout, so on a link that hangs a poll can wait that long; submitting and
    # status polling must never wait with it. Every outbox write stays on the deliverer's
    # own thread: the helper only fetches, and the next tick applies what it fetched.

    def _open_watch(self, row: OutboxRow) -> None:
        try:
            task = self.client.watch_start(f"{row.job_key}~w{uuid.uuid4().hex}", self._ref(row))
        except (Unreachable, WatchFailed):
            return
        self.outbox.update(row.job_key, watch_task=task, watch_started=self.outbox.clock.now())

    def _drop_watch(self, row: OutboxRow) -> None:
        self.outbox.update(row.job_key, watch_task=None, watch_started=None)

    def _watch_pass(self) -> None:
        if self._view_thread is not None:
            if self._view_thread.is_alive():
                return
            self._view_thread = None
            self._apply_views(self._view_box)
            self._view_box = {}
        now = self.outbox.clock.now()
        targets: list[tuple[str, str]] = []
        for row in self.outbox.watching():
            if (row.state in SETTLED or row.watch_task is None
                    or now - (row.watch_started or now) > self.watch_give_up):
                self._drop_watch(row)
            else:
                targets.append((row.job_key, row.watch_task))
        if not targets:
            return
        box: dict[str, tuple[str, Any]] = {}
        self._view_box = box

        def fetch() -> None:
            for index, (job_key, task) in enumerate(targets):
                try:
                    box[job_key] = (task, self.client.watch_poll(task))
                except Exception:  # no answer: the link is down for the others as well
                    for other_key, other_task in targets[index:]:
                        box[other_key] = (other_task, None)
                    return

        self._view_thread = threading.Thread(target=fetch, name="outlast-view", daemon=True)
        self._view_thread.start()

    def _apply_views(self, box: dict[str, tuple[str, Any]]) -> None:
        for job_key, (task, view) in box.items():
            row = self.outbox.get(job_key)
            if row is None or row.watch_task != task:
                continue  # that watch was dropped or replaced while the fetch was running
            if view is None or row.state in SETTLED:
                self._drop_watch(row)
                continue
            if view.done and view.reply is not None:
                self._drop_watch(row)
                reply = view.reply
                usable = (
                    reply.get("state") in _MAP
                    and reply.get("job_key") == row.job_key
                    and reply.get("input_sha256") == row.input_sha256
                    and reply.get("sender") == self.outbox.sender
                )
                if usable:
                    self._apply(self.outbox.get(job_key) or row, reply, "watch")
                continue
            if view.failed or view.done:
                self._drop_watch(row)
                continue
            # An empty step means the worker has not filled the view in yet.
            if view.step and (view.step, view.progress) != (row.step, row.progress):
                self.outbox.update(row.job_key, step=view.step, progress=view.progress)
                self._tell_progress(row.job_key, view.step, view.progress)

    def _tell_progress(self, job_key: str, step: str, fraction: float | None) -> None:
        """Best effort and not durable: called when a status reply or the view shows a step
        or fraction this outbox had not recorded."""
        if self.on_progress is None:
            return
        try:
            self.on_progress(job_key, step, fraction)
        except Exception:
            log.exception("on_progress failed for %s", job_key)

    # ---- failures and outages ------------------------------------------------------------

    def _bump(self, row: OutboxRow, source: str) -> None:
        if source == "submit":
            self.outbox.update(row.job_key, submit_n=row.submit_n + 1)
        elif source == "cancel":
            self.outbox.update(row.job_key, cancel_n=row.cancel_n + 1)

    def _bad_answer(self, row: OutboxRow, source: str, error_type: str) -> None:
        """An answer came back, but not a usable one: next attempt number, after a wait."""
        self._bump(row, source)
        self._no_answer(row, f"error: {error_type}"[:200])

    def _no_answer(self, row: OutboxRow, note: str, *, count_outage: bool = True) -> None:
        failures = row.failures + 1
        delay = self.poll_backoff.delay(failures, self._rng)
        now = self.outbox.clock.now()
        self.outbox.update(row.job_key, failures=failures, last_error=note, next_at=now + delay)
        if not count_outage:
            return
        since = self.outbox.meta_get("unreachable_since")
        if since is None:
            self.outbox.meta_set("unreachable_since", repr(now))
            return
        if now - float(since) >= self.unreachable_after and not self.outbox.meta_get("unreachable_alerted"):
            if self.on_unreachable is not None:
                try:
                    self.on_unreachable(float(since))
                except Exception:
                    log.exception("on_unreachable failed; it will be tried again")
                    return
            self.outbox.meta_set("unreachable_alerted", "1")

    def _answered(self) -> None:
        if self.outbox.meta_get("unreachable_since") is not None:
            self.outbox.meta_set("unreachable_since", None)
            self.outbox.meta_set("unreachable_alerted", None)

    # ---- callbacks -----------------------------------------------------------------------

    def _fire_callbacks(self) -> None:
        for row in self.outbox.awaiting_final_callback():
            if self.on_final is not None:
                try:
                    self.on_final(row.job_key, Outcome(row.state, row.result, row.error))
                except Exception:
                    log.exception("on_final failed for %s; it will be tried again", row.job_key)
                    continue
            crash.point("deliver.after_callback")
            self.outbox.update(row.job_key, final_notified=1)
        for row in self.outbox.awaiting_attention_callback():
            if self.on_attention is not None:
                try:
                    self.on_attention(row.job_key, row.state)
                except Exception:
                    log.exception("on_attention failed for %s; it will be tried again", row.job_key)
                    continue
            self.outbox.update(row.job_key, attention_notified=row.state)
