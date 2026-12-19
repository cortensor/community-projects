"""The deliverer against a scripted in-memory worker and a clock the test moves by hand."""

from __future__ import annotations

import threading
import time

import pytest

from outlast.a2a_adapter import Unreachable, WatchView
from outlast.clock import Clock
from outlast.deliverer import Deliverer
from outlast.outbox import Outbox

SENDER = "farm.field"


class ManualClock(Clock):
    def __init__(self) -> None:
        super().__init__(1)
        self.t = 1_000_000.0

    def now(self) -> float:
        return self.t

    def real(self, seconds: float) -> float:
        return 0.0

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class FakeWorker:
    """Speaks the wire protocol from memory. `script` injects replies or exceptions first."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.script: list = []

    def keys(self, method: str) -> list[str]:
        return [key for m, key in self.calls if m == method]

    def call(self, method: str, a2a_key: str, params: dict) -> dict:
        self.calls.append((method, a2a_key))
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            if item is not None:
                return item
        key = params["job_key"]
        job = self.jobs.get(key)
        if method == "outlast.submit":
            if job is None:
                job = self.jobs[key] = {
                    "state": "ACCEPTED", "job_key": key, "input_sha256": params["input_sha256"],
                    "sender": SENDER, "cursor": 0, "step": None, "result": None, "error": None,
                }
            elif job["input_sha256"] != params["input_sha256"]:
                return {"state": "CONFLICT", "job_key": key, "input_sha256": job["input_sha256"], "sender": SENDER}
            return dict(job)
        if job is None:
            return {"state": "UNKNOWN", "job_key": key}
        if method == "outlast.cancel":
            job["state"] = "CANCELLED"
        return dict(job)


class WatchingWorker(FakeWorker):
    """A worker with a live view whose polls can be made to hang, like a stalled link."""

    def __init__(self) -> None:
        super().__init__()
        self.hang = False
        self.release = threading.Event()
        self.view = WatchView(done=False, failed=False, step="read", progress=0.5, reply=None)

    def watch_start(self, a2a_key: str, params: dict) -> str:
        return "task-1"

    def watch_poll(self, task_id: str) -> WatchView:
        if self.hang:
            self.release.wait(5)
        return self.view


class Rig:
    def __init__(self, tmp_path, worker=None, **kw):
        self.clock = ManualClock()
        self.path = tmp_path / "outbox.db"
        self.outbox = Outbox(self.path, sender=SENDER, clock=self.clock)
        self.worker = worker or FakeWorker()
        self.finals: list = []
        self.attention: list = []
        self.alerts: list = []
        self.kw = kw
        self.deliverer = self.make()

    def make(self) -> Deliverer:
        return Deliverer(
            self.outbox, self.worker,
            on_final=lambda key, outcome: self.finals.append((key, outcome.state, outcome.result)),
            on_attention=lambda key, state: self.attention.append((key, state)),
            on_unreachable=lambda since: self.alerts.append(since),
            seed=3, **self.kw,
        )

    def step(self, seconds: float = 0.0) -> int:
        """Move the clock, then let the deliverer handle whatever is due."""
        self.clock.t += seconds
        return self.deliverer.tick()

    def row(self, key="k1"):
        return self.outbox.get(key)


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    r.outbox.submit("k1", "ledger.ingest", {"text": "12 birds die"})
    yield r
    r.outbox.close()


def test_happy_path_to_done_with_one_final_callback(rig):
    assert rig.step() == 1
    row = rig.row()
    assert row.state == "ACCEPTED" and row.input is None and row.input_sha256  # text cleared, digest kept
    assert rig.finals == []
    rig.worker.jobs["k1"].update(state="DONE", result={"rows": 1})
    rig.step(400)
    assert rig.row().state == "DONE" and rig.row().result == {"rows": 1}
    assert rig.finals == [("k1", "DONE", {"rows": 1})]
    calls_so_far = len(rig.worker.calls)
    rig.step(10_000)
    rig.step(10_000)
    assert len(rig.worker.calls) == calls_so_far and len(rig.finals) == 1  # final rows are left alone
    assert rig.worker.keys("outlast.submit") == ["k1~s1"]


def test_unreachable_reuses_the_same_attempt_number(rig):
    rig.worker.script = [Unreachable("refused"), Unreachable("timeout"), Unreachable("reset")]
    for _ in range(4):
        rig.step(400)
    assert rig.worker.keys("outlast.submit") == ["k1~s1"] * 4
    assert rig.row().state == "ACCEPTED" and rig.row().submit_n == 1


def test_error_reply_moves_to_the_next_attempt_number(rig):
    rig.worker.script = [
        {"state": "ERROR", "retryable": True, "error_type": "IN_PROGRESS"},
        {"state": "ERROR", "retryable": True, "error_type": "HANDLER_ERROR"},
    ]
    for _ in range(3):
        rig.step(400)
    assert rig.worker.keys("outlast.submit") == ["k1~s1", "k1~s2", "k1~s3"]
    assert rig.row().state == "ACCEPTED" and rig.row().last_error is None


def test_refusal_by_the_worker_is_final(rig):
    rig.worker.script = [{"state": "ERROR", "retryable": False, "error_type": "bad_request"}]
    rig.step()
    row = rig.row()
    assert row.state == "REJECTED" and row.error == {"type": "bad_request", "by": "worker"}
    assert rig.finals == [("k1", "REJECTED", None)]


def test_reply_for_another_job_or_sender_is_a_conflict(rig):
    rig.worker.script = [{"state": "DONE", "job_key": "k1", "input_sha256": "f" * 64, "sender": SENDER,
                          "result": {"someone": "else's"}}]
    rig.step()
    row = rig.row()
    assert row.state == "CONFLICT" and row.result is None
    assert rig.attention == [("k1", "CONFLICT")] and rig.finals == []
    rig.step(100_000)
    assert len(rig.worker.calls) == 1  # CONFLICT is final: an operator must look


def test_worker_reported_conflict(rig):
    rig.worker.jobs["k1"] = {"state": "DONE", "job_key": "k1", "input_sha256": "e" * 64, "sender": SENDER,
                             "cursor": 1, "step": None, "result": {"old": 1}, "error": None}
    rig.step()
    assert rig.row().state == "CONFLICT" and rig.attention == [("k1", "CONFLICT")]


def test_a2a_key_conflict_is_checked_through_status(rig):
    rig.worker.script = [{"state": "A2A_KEY_CONFLICT"}]  # then status says UNKNOWN: never stored
    rig.step()
    assert rig.row().state == "QUEUED" and rig.row().submit_n == 2
    rig.step(400)
    assert rig.row().state == "ACCEPTED"
    assert rig.worker.keys("outlast.submit") == ["k1~s1", "k1~s2"]


def test_a2a_key_conflict_confirmed_by_status_is_a_conflict(rig):
    rig.worker.jobs["k1"] = {"state": "DONE", "job_key": "k1", "input_sha256": "e" * 64, "sender": SENDER,
                             "cursor": 1, "step": None, "result": None, "error": None}
    rig.worker.script = [{"state": "A2A_KEY_CONFLICT"}]
    rig.step()
    assert rig.row().state == "CONFLICT"


def test_parked_job_is_polled_slowly_then_finishes(rig):
    rig.step()
    rig.worker.jobs["k1"]["state"] = "WAITING_APPROVAL"
    rig.step(400)
    assert rig.row().state == "PARKED" and rig.attention == [("k1", "PARKED")]
    assert rig.row().next_at == pytest.approx(rig.clock.t + 600)
    before = len(rig.worker.calls)
    rig.step(300)
    assert len(rig.worker.calls) == before  # not due yet
    rig.worker.jobs["k1"].update(state="DONE", result={"ok": 1})
    rig.step(301)
    assert rig.row().state == "DONE" and rig.finals == [("k1", "DONE", {"ok": 1})]
    assert rig.attention == [("k1", "PARKED")]


def test_dead_job_requeued_on_the_worker_comes_back(rig):
    rig.step()
    rig.worker.jobs["k1"].update(state="DEAD", error={"type": "ProviderError"})
    rig.step(400)
    assert rig.row().state == "DEAD" and rig.row().error == {"type": "ProviderError"}
    assert rig.attention == [("k1", "DEAD")]
    rig.worker.jobs["k1"].update(state="RUNNING", error=None)
    rig.step(601)
    assert rig.row().state == "ACCEPTED" and rig.row().worker_state == "RUNNING"
    rig.worker.jobs["k1"].update(state="DEAD", error={"type": "ProviderError"})
    rig.step(400)
    assert rig.attention == [("k1", "DEAD"), ("k1", "DEAD")]  # dying again is news again


def test_unknown_after_acceptance_is_missing(rig):
    rig.step()
    del rig.worker.jobs["k1"]
    rig.step(400)
    assert rig.row().state == "MISSING" and rig.attention == [("k1", "MISSING")]
    assert rig.worker.keys("outlast.submit") == ["k1~s1"]  # the text is gone; it cannot be resent


def test_callback_that_raises_is_retried_and_never_stops_the_loop(tmp_path):
    rig = Rig(tmp_path)
    seen = []

    def flaky(key, outcome):
        seen.append(key)
        if len(seen) == 1:
            raise RuntimeError("telegram is down")

    rig.deliverer = Deliverer(rig.outbox, rig.worker, on_final=flaky, seed=1)
    rig.outbox.submit("k1", "m", {"a": 1})
    rig.outbox.submit("k2", "m", {"a": 2})
    rig.step()
    for key in ("k1", "k2"):
        rig.worker.jobs[key]["state"] = "DONE"
    rig.step(400)
    assert seen == ["k1", "k2"]  # k1's failure did not stop k2
    rig.step(1)
    assert seen == ["k1", "k2", "k1"]
    rig.step(1)
    assert seen == ["k1", "k2", "k1"]
    rig.outbox.close()


def test_unreachable_alert_fires_once_per_outage(rig):
    rig.worker.script = [Unreachable("down")] * 40
    for _ in range(30):
        rig.step(400)
    assert len(rig.alerts) == 1  # 12,000 s unreachable, one alert after 7,200 s
    rig.worker.script = []
    rig.step(400)
    assert rig.row().state == "ACCEPTED"
    rig.worker.script = [Unreachable("down again")] * 40
    for _ in range(30):
        rig.step(400)
    assert len(rig.alerts) == 2


def test_poll_delay_grows_to_the_cap_and_resets_on_progress(rig):
    rig.step()
    ceilings = []
    for _ in range(9):
        row = rig.row()
        ceilings.append(min(300.0, 5.0 * 2 ** row.polls))
        assert 0 <= row.next_at - rig.clock.t <= ceilings[-1]
        rig.clock.t = row.next_at
        rig.deliverer.tick()
    assert ceilings == [5, 10, 20, 40, 80, 160, 300, 300, 300]
    rig.worker.jobs["k1"].update(state="RUNNING", cursor=1)
    rig.clock.t = rig.row().next_at
    rig.deliverer.tick()
    assert rig.row().polls == 0


def test_restart_continues_without_resubmitting(rig):
    rig.step()
    rig.deliverer = rig.make()  # a new process would build a new Deliverer on the same file
    rig.worker.jobs["k1"]["state"] = "DONE"
    rig.step(400)
    assert rig.row().state == "DONE" and rig.worker.keys("outlast.submit") == ["k1~s1"]
    assert len(rig.finals) == 1


def test_cancel_of_an_accepted_job_goes_to_the_worker(rig):
    rig.step()
    rig.outbox.cancel("k1")
    rig.step()
    assert rig.worker.keys("outlast.cancel") == ["k1~c1"]
    assert rig.row().state == "CANCELLED" and rig.finals == [("k1", "CANCELLED", None)]


def test_status_keys_are_fresh_every_time(rig):
    rig.step()
    for _ in range(3):
        rig.step(400)
    keys = rig.worker.keys("outlast.status")
    assert len(keys) == 3 and len(set(keys)) == 3 and all(k.startswith("k1~q") for k in keys)


def watching(tmp_path, view: WatchView | None = None) -> Rig:
    """A rig whose job k1 is RUNNING on the worker with a live view open."""
    worker = WatchingWorker()
    worker.view = view or worker.view
    rig = Rig(tmp_path, worker=worker, live_view=True)
    rig.progress = []
    rig.deliverer.on_progress = lambda key, step, fraction: rig.progress.append((key, step, fraction))
    rig.outbox.submit("k1", "ledger.ingest", {"text": "12 birds die"})
    rig.step()
    rig.worker.jobs["k1"]["state"] = "RUNNING"
    rig.step(400)
    assert rig.row().watch_task == "task-1"
    return rig


def step_until(rig: Rig, predicate, message: str) -> None:
    """Tick (without moving the clock) until the background view fetch has had its effect."""
    for _ in range(400):
        rig.step()
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError(message)


def test_view_reports_progress_once_per_change(tmp_path):
    rig = watching(tmp_path)
    step_until(rig, lambda: rig.progress, "no progress reported")
    for _ in range(20):
        rig.step()
        time.sleep(0.002)
    assert rig.progress == [("k1", "read", 0.5)]
    assert (rig.row().step, rig.row().progress) == ("read", 0.5)
    rig.outbox.close()


def test_a_hanging_view_poll_never_holds_up_delivery(tmp_path):
    """OpenMinion's job_status has a fixed 30 s timeout. On a link that hangs, the view may
    wait that long; submitting and status polling must not wait with it."""
    rig = watching(tmp_path)
    rig.worker.hang = True
    began = time.monotonic()
    rig.step(1)  # the view poll starts and hangs
    rig.worker.jobs["k1"].update(state="DONE", result=1)
    rig.step(400)
    rig.outbox.submit("k2", "ledger.ingest", {"text": "feed 3 bags"})
    rig.step()
    assert time.monotonic() - began < 2.0
    assert rig.row().state == "DONE" and rig.finals == [("k1", "DONE", 1)]
    assert rig.row("k2").state == "ACCEPTED"
    rig.worker.release.set()
    for _ in range(20):
        rig.step()
        time.sleep(0.005)
    assert rig.row().state == "DONE" and rig.finals == [("k1", "DONE", 1)]  # a late view changes nothing
    rig.outbox.close()


def test_a_finished_view_brings_the_result_early(tmp_path):
    rig = watching(tmp_path)
    done = dict(rig.worker.jobs["k1"], state="DONE", result=1)
    rig.worker.view = WatchView(done=True, failed=False, step="commit", progress=1.0, reply=done)
    polls_before = len(rig.worker.keys("outlast.status"))
    step_until(rig, lambda: rig.row().state == "DONE", "the view's result never arrived")
    assert rig.finals == [("k1", "DONE", 1)] and rig.row().watch_task is None
    assert len(rig.worker.keys("outlast.status")) == polls_before  # the view got there first
    rig.outbox.close()


def test_a_view_reply_for_another_job_is_ignored(tmp_path):
    rig = watching(tmp_path)
    other = dict(rig.worker.jobs["k1"], state="DONE", result=666, job_key="k9")
    rig.worker.view = WatchView(done=True, failed=False, step="commit", progress=1.0, reply=other)
    step_until(rig, lambda: rig.row().watch_task is None, "the odd watch was never dropped")
    assert rig.row().state == "ACCEPTED" and rig.finals == []
    rig.outbox.close()


def test_a_failed_view_is_dropped_and_polling_finishes_the_job(tmp_path):
    rig = watching(tmp_path)
    rig.worker.view = WatchView(done=False, failed=True, step="", progress=0.0, reply=None)
    step_until(rig, lambda: rig.row().watch_task is None, "the failed watch was never dropped")
    assert rig.row().state == "ACCEPTED"
    rig.worker.jobs["k1"].update(state="DONE", result=1)
    rig.step(400)
    assert rig.row().state == "DONE"
    rig.outbox.close()


def test_progress_is_reported_from_status_polls_when_the_view_is_off(tmp_path):
    rig = Rig(tmp_path)
    progress: list = []
    rig.deliverer.on_progress = lambda key, step, fraction: progress.append((key, step, fraction))
    rig.outbox.submit("k1", "ledger.ingest", {"text": "12 birds die"})
    rig.step()
    rig.worker.jobs["k1"].update(state="RUNNING", step="read", fraction=0.0)
    rig.step(400)
    rig.step(400)
    assert progress == [("k1", "read", 0.0)]
    rig.worker.jobs["k1"].update(step="commit", fraction=0.5)
    rig.step(400)
    assert progress == [("k1", "read", 0.0), ("k1", "commit", 0.5)]
    rig.outbox.close()


def test_progress_is_reported_once_whichever_source_learns_it_first(tmp_path):
    rig = Rig(tmp_path, worker=WatchingWorker(), live_view=True)
    progress: list = []
    rig.deliverer.on_progress = lambda key, step, fraction: progress.append((key, step, fraction))
    rig.outbox.submit("k1", "ledger.ingest", {"text": "12 birds die"})
    rig.step()
    rig.worker.jobs["k1"].update(state="RUNNING", step="read", fraction=0.5)  # the view says the same
    for _ in range(6):
        rig.step(400)  # a status poll each time, and view fetches in between
        for _ in range(10):
            rig.step()
            time.sleep(0.002)
    assert progress == [("k1", "read", 0.5)]
    rig.outbox.close()


def test_a_view_that_has_no_step_yet_reports_nothing(tmp_path):
    rig = watching(tmp_path, WatchView(done=False, failed=False, step="", progress=0.0, reply=None))
    for _ in range(20):
        rig.step()
        time.sleep(0.002)
    assert rig.progress == []
    rig.outbox.close()


# ---- found by the final review --------------------------------------------------------------

def test_cancelling_an_unsent_job_while_another_is_on_the_wire_keeps_it_cancelled(tmp_path):
    """The tick works from a list it read earlier. A job cancelled since then must not go out."""

    class CancelsMeanwhile(FakeWorker):
        def call(self, method, a2a_key, params):
            if a2a_key == "k1~s1":  # while k1 is on the wire, the application cancels k2
                rig.outbox.cancel("k2")
            return super().call(method, a2a_key, params)

    rig = Rig(tmp_path, worker=CancelsMeanwhile())
    rig.outbox.submit("k1", "m", {"n": 1})
    rig.outbox.submit("k2", "m", {"n": 2})
    rig.step()
    assert rig.row("k2").state == "CANCELLED" and rig.row("k2").input is None
    assert rig.worker.keys("outlast.submit") == ["k1~s1"] and "k2" not in rig.worker.jobs
    assert ("k2", "CANCELLED", None) in rig.finals
    rig.outbox.close()


def test_one_answer_that_never_came_ends_the_tick(tmp_path):
    """With the link down every further row would wait out its own timeout in the same tick."""
    rig = Rig(tmp_path)
    for key in ("k1", "k2", "k3"):
        rig.outbox.submit(key, "m", {"n": key})
    rig.worker.script = [Unreachable("link down")]
    rig.step()
    assert rig.worker.calls == [("outlast.submit", "k1~s1")]
    rig.step()  # k1 is backing off; the two that were not tried are still due
    assert rig.worker.keys("outlast.submit") == ["k1~s1", "k2~s1", "k3~s1"]
    rig.outbox.close()


def test_a_job_the_worker_refuses_keeps_its_input_on_the_sender(rig):
    """The worker stored nothing, so the sender's copy is the only one there is."""
    rig.worker.script = [{"state": "ERROR", "retryable": False, "error_type": "hash_mismatch"}]
    rig.step()
    row = rig.row()
    assert row.state == "REJECTED" and row.error == {"type": "hash_mismatch", "by": "worker"}
    assert row.input == {"text": "12 birds die"}


def test_input_with_integer_keys_is_accepted_over_the_wire(tmp_path):
    import json

    from outlast.service import JobService
    from outlast.store import JobStore

    store = JobStore(tmp_path / "jobs.db")
    service = JobService(store)

    class Wire:
        """Params go through JSON, as over HTTP, and reach the real service."""

        def call(self, method, a2a_key, params):
            return getattr(service, method.split(".")[1])(json.loads(json.dumps(params)), SENDER)

    box = Outbox(tmp_path / "outbox.db", sender=SENDER)
    box.submit("k1", "m", {"deaths_by_pen": {3: 12, 10: 4}})
    Deliverer(box, Wire()).tick()
    assert box.get("k1").state == "ACCEPTED" and box.get("k1").error is None
    assert store.get("k1").input == {"deaths_by_pen": {"10": 4, "3": 12}}
    store.close()
    box.close()


def test_a_row_due_further_ahead_than_any_backoff_could_put_it_is_sent_now(rig):
    """The sender's clock was wrong and has been set back: nothing may wait for the old time."""
    rig.outbox.update("k1", next_at=rig.clock.t + 10 * 86_400)
    rig.step()
    assert rig.worker.keys("outlast.submit") == ["k1~s1"]


def test_a_client_that_speaks_as_someone_else_is_refused_when_the_deliverer_is_built(tmp_path):
    class Named(FakeWorker):
        from_agent = "someone.else"

    box = Outbox(tmp_path / "outbox.db", sender=SENDER)
    with pytest.raises(ValueError, match="someone.else"):
        Deliverer(box, Named())
    Named.from_agent = SENDER
    Deliverer(box, Named())
    box.close()


def test_a_token_in_an_unreachable_error_is_not_kept_in_the_outbox(rig, monkeypatch):
    token = "tok_FAKE0123456789abcdefXYZ"
    monkeypatch.setenv("OUTLAST_A2A_TOKEN", token)
    rig.worker.script = [Unreachable(f"401 for bearer {token}")]
    rig.step(400)
    assert rig.row().last_error == "unreachable: 401 for bearer ***"
