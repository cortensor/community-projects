"""Outlast's submit, status, cancel and watch over real OpenMinion A2A HTTP."""

from __future__ import annotations

import threading
import time

import pytest

from outlast.a2a_adapter import A2AClient, A2AWorkerEndpoint, Unreachable
from outlast.hashing import input_sha256
from outlast.service import JobService
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

TOKEN = "test-token-" + "x" * 24
INPUT = {"text": "12 birds die for pen 3, sell 20 crate ₦4,800 each 🐔"}


def req(key="tg:1:1", input=INPUT, method="wf"):
    return {"job_key": key, "method": method, "input": input, "input_sha256": input_sha256(method, input)}


def ref(key="tg:1:1", input=INPUT, method="wf"):
    return {"job_key": key, "input_sha256": input_sha256(method, input)}


class Rig:
    def __init__(self, tmp_path):
        self.bench = Bench(tmp_path)
        self.release = threading.Event()
        self.release.set()
        rig = self

        @workflow("wf", registry=self.bench.registry)
        class Flow:
            @step
            def read(ctx):
                rig.release.wait(10)
                return {"echo": ctx.input["text"]}

        worker = self.bench.start()
        self.service = JobService(self.bench.store, worker)
        self.endpoint = A2AWorkerEndpoint(
            self.service, agent_id="farm.office", a2a_db=tmp_path / "a2a.db", token=TOKEN,
            port=0, heartbeat_interval=0.1,
            watch_max_seconds=20_000,  # 10 s real on the 2000x test clock
        )
        self.endpoint.start()
        self.url = f"http://127.0.0.1:{self.endpoint.port}"
        self.client = self.make_client()

    def make_client(self, sender="farm.field", token=TOKEN, url=None):
        return A2AClient(url or self.url, token, from_agent=sender, to_agent="farm.office", timeout_ms=5000)

    def kinds(self, key="tg:1:1"):
        return [e.kind for e in self.bench.store.events(job_key=key)]

    def close(self):
        self.release.set()
        self.endpoint.stop()
        self.bench.close()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.close()


def test_submit_status_cancel_over_http(rig):
    accepted = rig.client.call("outlast.submit", "tg:1:1~s1", req())
    assert accepted["state"] in ("ACCEPTED", "RUNNING", "DONE") and accepted["sender"] == "farm.field"
    rig.bench.wait("tg:1:1", "DONE")
    status = rig.client.call("outlast.status", "tg:1:1~q1", ref())
    assert status["state"] == "DONE" and status["result"] == {"echo": INPUT["text"]}

    rig.release.clear()
    rig.client.call("outlast.submit", "tg:1:2~s1", req("tg:1:2"))
    cancelled = rig.client.call("outlast.cancel", "tg:1:2~c1", ref("tg:1:2"))
    assert cancelled["state"] == "CANCELLED"
    assert rig.client.call("outlast.status", "x~q1", ref("never-sent"))["state"] == "UNKNOWN"


def test_non_ascii_input_round_trips_without_conflict(rig):
    reply = rig.client.call("outlast.submit", "tg:1:1~s1", req())
    assert reply["state"] != "CONFLICT"
    assert reply["input_sha256"] == input_sha256("wf", INPUT)
    assert rig.bench.wait("tg:1:1", "DONE").input == INPUT


def test_wrong_token_is_an_error_reply_and_dead_port_is_unreachable(rig):
    reply = rig.make_client(token="wrong").call("outlast.status", "k~q1", ref())
    assert reply == {"state": "ERROR", "retryable": True, "error_type": "UNAUTHORIZED"}
    rig.endpoint.stop()
    with pytest.raises(Unreachable):
        rig.client.call("outlast.status", "k~q2", ref())


def test_same_a2a_key_replay_runs_the_handler_once(rig):
    first = rig.client.call("outlast.submit", "tg:1:1~s1", req())
    replay = rig.client.call("outlast.submit", "tg:1:1~s1", req())
    assert replay["job_key"] == first["job_key"] == "tg:1:1"
    assert rig.kinds().count("accepted") == 1 and "duplicate_submit" not in rig.kinds()
    rig.client.call("outlast.submit", "tg:1:1~s2", req())  # a new attempt number reaches the store
    assert rig.kinds().count("duplicate_submit") == 1
    assert len(rig.bench.store.list_jobs()) == 1


def test_b4_conflict_detected_through_outlast(rig):
    """What stock A2A jobs get wrong (canary B4) cannot happen through Outlast."""
    rig.client.call("outlast.submit", "tg:1:1~s1", req())
    rig.bench.wait("tg:1:1", "DONE")
    changed = {"text": "sell 999 crate"}

    same_key = rig.client.call("outlast.submit", "tg:1:1~s1", req(input=changed))
    assert same_key == {"state": "A2A_KEY_CONFLICT"}
    new_attempt = rig.client.call("outlast.submit", "tg:1:1~s2", req(input=changed))
    assert new_attempt["state"] == "CONFLICT" and "result" not in new_attempt
    assert new_attempt["input_sha256"] == input_sha256("wf", INPUT)

    other = rig.make_client(sender="other.agent")
    for reply in (other.call("outlast.submit", "tg:1:1~s1", req()),
                  other.call("outlast.status", "tg:1:1~q9", ref())):
        assert reply["state"] == "CONFLICT" and "result" not in reply and reply["sender"] == "farm.field"
    assert rig.bench.store.get("tg:1:1").input == INPUT


def test_a_handler_that_blows_up_is_an_error_reply_and_poisons_nothing(rig, monkeypatch):
    def boom(params, from_agent):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(rig.service, "status", boom)
    reply = rig.client.call("outlast.status", "k~q1", ref())
    assert reply == {"state": "ERROR", "retryable": True, "error_type": "RuntimeError"}
    monkeypatch.undo()
    assert rig.client.call("outlast.status", "k~q2", ref())["state"] == "UNKNOWN"


def test_unknown_method_is_refused(rig):
    reply = rig.client.call("outlast.nonsense", "k~x1", ref())
    assert reply["state"] == "ERROR" and reply["retryable"] is False


def test_watch_reports_step_and_progress_then_the_final_snapshot(rig):
    rig.release.clear()
    rig.client.call("outlast.submit", "tg:1:1~s1", req())
    rig.bench.wait("tg:1:1", "RUNNING")
    task = rig.client.watch_start("tg:1:1~w1", ref())
    deadline = time.monotonic() + 5
    view = rig.client.watch_poll(task)
    while view.step != "read" and time.monotonic() < deadline:
        time.sleep(0.05)
        view = rig.client.watch_poll(task)
    assert not view.done and not view.failed and view.step == "read"
    rig.release.set()
    while not view.done and time.monotonic() < deadline:
        time.sleep(0.05)
        view = rig.client.watch_poll(task)
    assert view.done and view.reply["state"] == "DONE" and view.reply["result"] == {"echo": INPUT["text"]}
    assert rig.client.watch_poll("no-such-task").failed


def test_endpoint_refuses_an_empty_token(tmp_path):
    bench = Bench(tmp_path)
    try:
        with pytest.raises(ValueError):
            A2AWorkerEndpoint(JobService(bench.store), agent_id="a", a2a_db=tmp_path / "a.db", token=" ")
    finally:
        bench.close()


def test_watch_start_failures_are_always_watch_failed(rig):
    """Whatever the transport says when a watch cannot be opened, the caller sees WatchFailed
    (or Unreachable), never another exception: the live view must not be able to break delivery."""
    from openminion.modules.a2a.errors import A2AError

    from outlast.a2a_adapter import WatchFailed

    class Refusing:
        def __init__(self, code: str) -> None:
            self.code = code

        def job_start(self, envelope):
            raise A2AError(self.code, "refused")

    for code in ("IDEMPOTENCY_CONFLICT", "AGENT_NOT_FOUND", "RATE_LIMITED"):
        rig.client.transport = Refusing(code)
        with pytest.raises(WatchFailed):
            rig.client.watch_start("k1~w1", {"job_key": "k1"})


def test_many_requests_leave_no_open_files_behind(rig):
    """Status polls arrive for as long as a job lives. Each must cost nothing that stays."""
    import os

    rig.client.call("outlast.submit", "tg:1:1~s1", req())
    rig.bench.wait("tg:1:1", "DONE")
    for i in range(20):
        rig.client.call("outlast.status", f"tg:1:1~qwarm{i}", ref())
    before = len(os.listdir("/dev/fd"))
    for i in range(200):
        assert rig.client.call("outlast.status", f"tg:1:1~q{i}", ref())["state"] == "DONE"
    assert len(os.listdir("/dev/fd")) - before <= 6


def test_oversized_a2a_state_is_started_afresh(tmp_path):
    """OpenMinion never prunes its idempotency records, and every status poll adds one. The
    A2A state file holds nothing Outlast needs after a restart, so past a size limit the
    endpoint starts with a new one. Jobs live in the job store and are untouched."""
    first = Rig(tmp_path)
    first.client.call("outlast.submit", "tg:1:1~s1", req())
    first.bench.wait("tg:1:1", "DONE")
    first.endpoint.stop()
    a2a_db = tmp_path / "a2a.db"
    size_before = a2a_db.stat().st_size
    assert size_before > 0

    endpoint = A2AWorkerEndpoint(
        first.service, agent_id="farm.office", a2a_db=a2a_db, token=TOKEN, port=0,
        max_state_bytes=size_before - 1,
    )
    endpoint.start()
    try:
        assert endpoint.state_rotations == 1
        client = A2AClient(f"http://127.0.0.1:{endpoint.port}", TOKEN, from_agent="farm.field",
                           to_agent="farm.office", timeout_ms=5000)
        again = client.call("outlast.submit", "tg:1:1~s1", req())  # replayed after the rotation
        assert again["state"] == "DONE"
        assert first.kinds().count("accepted") == 1 and "duplicate_submit" in first.kinds()
    finally:
        endpoint.stop()
        first.bench.close()

    keeps = A2AWorkerEndpoint(first.service, agent_id="farm.office", a2a_db=a2a_db, token=TOKEN, port=0)
    keeps.start()
    try:
        assert keeps.state_rotations == 0  # under the default limit the file is kept
    finally:
        keeps.stop()


def test_listening_beyond_this_machine_has_to_be_asked_for(tmp_path):
    """The A2A port speaks plain HTTP: its token would cross the network in clear."""

    def endpoint(**kw):
        return A2AWorkerEndpoint(object(), agent_id="office", a2a_db=tmp_path / "a2a.db", token=TOKEN, **kw)

    for host in ("0.0.0.0", "::", "192.168.1.20", "office.example"):
        with pytest.raises(ValueError, match="public=True"):
            endpoint(host=host)
    for host in ("127.0.0.1", "localhost", "::1"):
        endpoint(host=host)
    endpoint(host="0.0.0.0", public=True)  # e.g. a container whose platform terminates TLS in front
