"""Two real processes and a real A2A link between them, and the things that go wrong:
either side killed at its worst moment, the link cut, hung or losing replies, the worker
frozen, the worker absent. Every test ends on the same condition: one ledger row per job
key, carrying the hash of what was first submitted, the sender's row DONE, the owner told.
"""

from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

import pytest

from outlast.a2a_adapter import A2AClient
from outlast.chaos.partition import Partition
from outlast.clock import Clock
from outlast.errors import InputConflict
from outlast.hashing import input_sha256
from outlast.outbox import Outbox
from outlast.store import JobStore
from outlast.testing import crash, procs
from outlast.testing.bystander import a2actl_agents_list

pytestmark = pytest.mark.slow

OFFICE = str(Path(__file__).with_name("office_proc.py"))
FIELD = str(Path(__file__).with_name("field_proc.py"))
TOKEN = "resilience-" + "t" * 24
METHOD = "ledger.ingest"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Site:
    """An office (worker) and one or more field senders, each its own process and directory."""

    def __init__(self, root: Path, speed: float = 200) -> None:
        self.root = root
        self.speed = speed
        self.clock = Clock(speed)
        self.port = free_port()  # fixed, so a restarted office is found at the same address
        self.office_dir = root / "office"
        self.office: procs.Proc | None = None
        self.partition: Partition | None = None
        self.texts: dict[str, str] = {}  # job_key -> the text submitted first
        self._outboxes: dict[str, Outbox] = {}
        self._store: JobStore | None = None

    def env(self, **extra) -> dict[str, str]:
        base = {"OUTLAST_CLOCK_SPEED": str(self.speed), "OFFICE_TOKEN": TOKEN}
        return {**base, **{k: str(v) for k, v in extra.items()}}

    def start_office(self, **env) -> procs.Proc:
        self.office = procs.spawn([sys.executable, OFFICE, str(self.office_dir)],
                                  env=self.env(OFFICE_PORT=self.port, **env))
        return self.office

    def cut_in(self) -> Partition:
        """Put a proxy on the link, so the test can cut it."""
        self.partition = Partition("127.0.0.1", self.port)
        self.partition.start()
        return self.partition

    def start_field(self, name: str = "field", **env) -> procs.Proc:
        port = self.partition.port if self.partition is not None else self.port
        return procs.spawn([sys.executable, FIELD, str(self.root / name)],
                           env=self.env(OFFICE_URL=f"http://127.0.0.1:{port}", **env))

    def outbox(self, name: str = "field", sender: str = "farm.field") -> Outbox:
        if name not in self._outboxes:
            (self.root / name).mkdir(parents=True, exist_ok=True)
            self._outboxes[name] = Outbox(self.root / name / "outbox.db", sender=sender, clock=self.clock)
        return self._outboxes[name]

    def submit(self, key: str, text: str = "12 birds die", name: str = "field",
               sender: str = "farm.field") -> bool:
        self.texts.setdefault(key, text)
        return self.outbox(name, sender).submit(key, METHOD, {"text": text})

    def row(self, key: str, name: str = "field"):
        return self.outbox(name).get(key)

    def wait_row(self, key: str, *states: str, name: str = "field", timeout: float = 30.0):
        deadline = time.monotonic() + timeout
        while True:
            row = self.row(key, name)
            if row is not None and row.state in states:
                return row
            if time.monotonic() > deadline:
                office = self.office.output()[-1500:] if self.office else ""
                raise AssertionError(
                    f"{name}/{key}: outbox {row.state if row else None} (failures {row.failures if row else '-'}, "
                    f"{row.last_error if row else ''}), wanted {states}; worker job: {self.job(key)}\n{office}"
                )
            time.sleep(0.02)

    @property
    def store(self) -> JobStore:
        if self._store is None:
            self.office_dir.mkdir(parents=True, exist_ok=True)
            self._store = JobStore(self.office_dir / "jobs.db", clock=self.clock)
        return self._store

    def job(self, key: str):
        return self.store.get(key)

    def step_running(self, key: str, name: str = "read") -> bool:
        return any(s.name == name and s.state == "RUNNING" for s in self.store.steps(key))

    def ledger(self) -> list[tuple[str, str]]:
        rows = self.store.connection().execute("SELECT job_key, input_sha256 FROM ledger ORDER BY id")
        return [(r[0], r[1]) for r in rows]

    def callbacks(self, name: str = "field", kind: str = "final") -> list[dict]:
        path = self.root / name / "callbacks.jsonl"
        if not path.exists():
            return []
        lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return [c for c in lines if c["kind"] == kind]

    def assert_exactly_once(self, *keys: str, name: str = "field") -> None:
        """The oracle condition every test ends on."""
        expected = sorted((key, input_sha256(METHOD, {"text": self.texts[key]})) for key in keys)
        assert sorted(self.ledger()) == expected
        for key in keys:
            row = self.row(key, name)
            assert (row.state, row.result, row.input) == ("DONE", 1, None), row
        procs.wait_until(lambda: {c["job_key"] for c in self.callbacks(name)} >= set(keys),
                         message="the final callbacks")
        assert {c["state"] for c in self.callbacks(name) if c["job_key"] in keys} == {"DONE"}

    def close(self) -> None:
        if self.partition is not None:
            self.partition.stop()
        for outbox in self._outboxes.values():
            outbox.close()
        if self._store is not None:
            self._store.close()


@pytest.fixture
def make(tmp_path):
    made: list[Site] = []

    def build(speed: float = 200) -> Site:
        made.append(Site(tmp_path, speed))
        return made[-1]

    yield build
    procs.kill_all()
    for built in made:
        built.close()


@pytest.fixture
def site(make) -> Site:
    return make()


# ---- the five stock-A2A failures (tests/canaries), through Outlast ---------------------------


def test_b1_transient_failure_then_recovery(site):
    """Stock A2A keeps a failed job failed under its key. Here the worker retries the step
    itself and the sender never has to resubmit."""
    site.start_office(FAIL_FIRST=3)
    site.start_field()
    site.submit("k1")
    site.wait_row("k1", "DONE")
    [read] = [s for s in site.store.steps("k1") if s.name == "read"]
    assert read.attempts == 4 and site.row("k1").submit_n == 1
    site.assert_exactly_once("k1")


def test_b2_worker_killed_mid_job(site):
    site.start_office(STEP_SLEEP=1.5)
    site.start_field()
    site.submit("k1")
    procs.wait_until(lambda: site.step_running("k1"), message="step read running")
    site.office.kill()
    assert site.job("k1").state == "RUNNING" and site.ledger() == []
    site.start_office()
    site.wait_row("k1", "DONE")
    site.assert_exactly_once("k1")


def test_b3_twelve_jobs_worker_killed_before_most_start(site):
    keys = [f"k{i:02d}" for i in range(12)]
    site.start_office(STEP_SLEEP=0.4)
    site.start_field()
    for key in keys:
        site.submit(key, text=f"report {key}")
    procs.wait_until(lambda: sum(site.store.count_by_state().values()) == 12 and site.ledger(),
                     timeout=20, interval=0.01, message="all twelve accepted and the first one done")
    site.office.kill()
    never_started = site.store.count_by_state().get("ACCEPTED", 0)
    assert never_started >= 1, "every job had started before the kill; the test would show nothing"
    site.start_office()
    for key in keys:
        site.wait_row(key, "DONE", timeout=60)
    site.assert_exactly_once(*keys)


def test_b4_duplicate_key_other_input_is_conflict_first_wins(site):
    """Stock A2A tells the second caller the first caller's job succeeded. Here the second
    caller is told CONFLICT, whether it differs by input or by sender, and nothing is written."""
    site.start_office()
    site.start_field()
    site.submit("k1", "12 birds die")
    site.wait_row("k1", "DONE")
    with pytest.raises(InputConflict):  # the same outbox refuses it before anything is sent
        site.outbox().submit("k1", METHOD, {"text": "120 birds die"})

    site.submit("k1", "120 birds die", name="second")  # another device, same sender name
    site.start_field("second")
    site.submit("k1", "12 birds die", name="other", sender="farm.other")  # same input, other sender
    site.start_field("other", SENDER="farm.other")
    for name in ("second", "other"):
        row = site.wait_row("k1", "CONFLICT", name=name)
        assert row.result is None
        procs.wait_until(lambda name=name: site.callbacks(name, "attention"), message="attention callback")
        assert [(c["job_key"], c["state"]) for c in site.callbacks(name, "attention")] == [("k1", "CONFLICT")]
        assert site.callbacks(name, "final") == []
    site.assert_exactly_once("k1")


def test_b5_bystander_cli_during_long_job(make):
    """Stock A2A: a read-only CLI run on the worker's machine fails every job older than the
    stale limit. Here the work does not ride on an A2A job, and the live view's job is kept alive."""
    site = make(speed=20)  # the view's 120 s limit is 6 s real: longer than the stale limit below
    site.start_office(STEP_SLEEP=6, STALE=2)
    site.start_field(LIVE_VIEW=1)
    site.submit("k1")
    task = procs.wait_until(lambda: (row := site.row("k1")) and row.watch_task, message="live view open")
    time.sleep(3.0)  # the A2A watch job is now older than the stale limit
    bystander = a2actl_agents_list(site.office_dir / "a2a.db", stale=2)
    assert bystander.returncode == 0, bystander.stdout + bystander.stderr
    client = A2AClient(f"http://127.0.0.1:{site.port}", TOKEN, from_agent="farm.field", to_agent="farm.office")
    view = client.watch_poll(task)
    assert view.failed is False and view.done is False  # still open: the bystander did not end it
    site.wait_row("k1", "DONE", timeout=60)
    site.assert_exactly_once("k1")


# ---- duplicates --------------------------------------------------------------------------------


def test_duplicate_submit_three_times_one_row(site):
    site.start_office(STEP_SLEEP=0.3)
    site.start_field()
    assert [site.submit("k1") for _ in range(3)] == [True, False, False]
    site.submit("k1", name="second")  # another device with an empty outbox sends the same report
    site.start_field("second")
    site.wait_row("k1", "DONE")
    site.wait_row("k1", "DONE", name="second")
    assert [e.kind for e in site.store.events(job_key="k1")].count("accepted") == 1
    site.assert_exactly_once("k1")
    site.assert_exactly_once("k1", name="second")


# ---- the sender dies ---------------------------------------------------------------------------

SENDER_KILLS = {
    "deliver.before_submit": "before_submit",
    "deliver.after_submit": "between_submit_and_ack",
    "deliver.after_status": "while_polling",
    "deliver.after_callback": "between_callback_and_mark",
}


def test_sender_kill_cases_cover_every_point():
    assert set(SENDER_KILLS) == set(crash.DELIVERER_POINTS)


@pytest.mark.parametrize("point", list(SENDER_KILLS), ids=list(SENDER_KILLS.values()))
def test_sender_killed(site, point):
    site.start_office(STEP_SLEEP=0.3)
    site.submit("k1")
    first = site.start_field(OUTLAST_CRASH_AT=point)
    assert first.wait_exit(20) == -9, first.output()  # died by SIGKILL at the crash point
    row = site.row("k1")
    if point == "deliver.before_submit":
        assert row.state == "QUEUED" and site.job("k1") is None
    elif point == "deliver.after_submit":
        assert row.state == "QUEUED" and site.job("k1") is not None  # the worker has it; the sender does not know
    elif point == "deliver.after_status":
        assert row.state == "ACCEPTED"
    else:
        assert row.state == "DONE" and not row.final_notified  # the owner was told; the mark was not written

    site.start_field()
    site.wait_row("k1", "DONE")
    assert site.row("k1").submit_n == 1
    site.assert_exactly_once("k1")
    told = len(site.callbacks())
    assert told == (2 if point == "deliver.after_callback" else 1)  # callbacks are at-least-once


# ---- the link fails ----------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["drop", "stall"])
def test_partition_during_submit_and_during_poll(site, mode):
    site.start_office(STEP_SLEEP=2.0)
    link = site.cut_in()
    site.start_field(CALL_TIMEOUT_MS=500)
    getattr(link, mode)()
    site.submit("k1")
    procs.wait_until(lambda: site.row("k1").failures >= 2, timeout=30, message="two failed tries")
    assert site.row("k1").state == "QUEUED" and site.job("k1") is None
    link.heal()
    site.wait_row("k1", "ACCEPTED")

    getattr(link, mode)()  # cut again while the sender is polling
    procs.wait_until(lambda: site.job("k1").state == "DONE", timeout=30,
                     message="the worker finishing behind the partition")
    assert site.row("k1").state == "ACCEPTED"  # the sender cannot know yet
    link.heal()
    site.wait_row("k1", "DONE")
    site.assert_exactly_once("k1")


def test_submit_reply_lost_in_transit(site):
    """The request arrives and the job runs to its end; the sender never hears the answer."""
    site.start_office(STEP_SLEEP=0.3)
    link = site.cut_in()
    site.start_field(CALL_TIMEOUT_MS=500)
    link.mute()
    site.submit("k1")
    procs.wait_until(lambda: (job := site.job("k1")) and job.state == "DONE", timeout=30,
                     message="the worker finishing a job the sender thinks is unsent")
    procs.wait_until(lambda: site.row("k1").failures >= 2, timeout=30, message="two unanswered tries")
    assert site.row("k1").state == "QUEUED"
    link.heal()
    site.wait_row("k1", "DONE")
    site.assert_exactly_once("k1")


# ---- the worker is frozen, absent, or dies while answering -------------------------------------


def test_worker_suspended_ten_seconds(site):
    site.start_office(STEP_SLEEP=1.0)
    site.start_field(CALL_TIMEOUT_MS=500)
    site.submit("k1")
    procs.wait_until(lambda: site.step_running("k1"), message="step read running")
    site.office.suspend()
    time.sleep(10.0)
    row = site.row("k1")
    assert row.state == "ACCEPTED" and row.failures >= 1 and site.ledger() == []
    site.office.resume()
    site.wait_row("k1", "DONE")
    site.assert_exactly_once("k1")


def test_worker_down_at_submit_time_delivered_when_it_comes_up(site):
    site.start_field()
    site.submit("k1")
    procs.wait_until(lambda: site.row("k1").failures >= 3, timeout=30, message="three failed tries")
    row = site.row("k1")
    assert row.state == "QUEUED" and row.last_error.startswith("unreachable")
    site.start_office()
    site.wait_row("k1", "DONE")
    assert site.row("k1").submit_n == 1
    site.assert_exactly_once("k1")


@pytest.mark.parametrize("moment", ["before", "after"])
def test_worker_killed_inside_submit_handler(site, moment):
    """The worker dies while answering the submit call. OpenMinion's record for that call
    stays IN_PROGRESS, so the same key can never be answered; the sender must get the job
    accepted anyway, once."""
    office = site.start_office(SUBMIT_CRASH=moment)
    site.start_field()
    site.submit("k1")
    assert office.wait_exit(20) == -9, office.output()
    assert (site.job("k1") is not None) == (moment == "after")
    site.start_office(SUBMIT_CRASH=moment)  # armed once per directory: it will not die again
    site.wait_row("k1", "DONE")
    assert site.row("k1").submit_n == 2  # attempt 1's slot is stuck; attempt 2 got through
    assert [e.kind for e in site.store.events(job_key="k1")].count("accepted") == 1
    site.assert_exactly_once("k1")
