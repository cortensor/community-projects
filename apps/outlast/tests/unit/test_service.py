from __future__ import annotations

import json
import threading
import time

import pytest

from outlast.hashing import input_sha256
from outlast.service import JobService
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

INPUT = {"text": "12 birds die for pen 3 ₦4,800"}
DIGEST = input_sha256("wf", INPUT)


def req(key="k1", input=INPUT, method="wf", digest=None):
    return {"job_key": key, "method": method, "input": input,
            "input_sha256": digest or input_sha256(method, input)}


def ref(key="k1", digest=DIGEST):
    return {"job_key": key, "input_sha256": digest}


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


@pytest.fixture
def service(bench):
    return JobService(bench.store)


def test_submit_new_then_same_again(service, bench):
    first = service.submit(req(), "field")
    assert first["state"] == "ACCEPTED" and first["job_key"] == "k1"
    assert first["input_sha256"] == DIGEST and first["sender"] == "field"
    again = service.submit(req(), "field")
    assert again["state"] == "ACCEPTED"
    assert len(bench.store.list_jobs()) == 1
    assert "input" not in first
    json.dumps(first)


def test_submit_other_input_or_sender_is_conflict_and_leaks_nothing(service, bench):
    service.submit(req(), "field")
    other_input = service.submit(req(input={"text": "13 birds"}), "field")
    assert other_input["state"] == "CONFLICT"
    assert other_input["input_sha256"] == DIGEST and other_input["sender"] == "field"
    other_sender = service.submit(req(), "someone-else")
    assert other_sender["state"] == "CONFLICT" and other_sender["sender"] == "field"
    for reply in (other_input, other_sender):
        assert "result" not in reply and "error" not in reply
    assert bench.store.get("k1").input == INPUT


def test_submit_with_wrong_digest_is_refused(service, bench):
    reply = service.submit(req(digest="0" * 64), "field")
    assert reply == {"state": "ERROR", "retryable": False, "error_type": "hash_mismatch", "job_key": "k1"}
    assert bench.store.get("k1") is None


@pytest.mark.parametrize("params", [{}, {"job_key": "k"}, {"job_key": "", "method": "m", "input": {}},
                                    {"job_key": "k", "method": "m", "input": [1]}, None])
def test_malformed_submit_is_a_refusal_not_an_exception(service, params):
    reply = service.submit(params, "field")
    assert reply["state"] == "ERROR" and reply["retryable"] is False
    assert reply["error_type"] == "bad_request"


def test_status_unknown_and_known(service):
    assert service.status(ref("nope"), "field") == {"state": "UNKNOWN", "job_key": "nope"}
    service.submit(req(), "field")
    reply = service.status(ref(), "field")
    assert reply["state"] == "ACCEPTED" and reply["cursor"] == 0 and reply["result"] is None


def test_status_by_another_sender_or_hash_gets_no_result(service, bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def only(ctx):
            return {"secret": "ledger row"}

    bench.start()
    service.submit(req(), "field")
    bench.wait("k1", "DONE")
    assert service.status(ref(), "field")["result"] == {"secret": "ledger row"}
    for reply in (service.status(ref(), "someone-else"), service.status(ref(digest="f" * 64), "field")):
        assert reply["state"] == "CONFLICT" and "result" not in reply


def test_cancel(service, bench):
    service.submit(req(), "field")
    assert service.cancel(ref(), "field")["state"] == "CANCELLED"
    assert service.cancel(ref(), "field")["state"] == "CANCELLED"
    assert service.cancel(ref("nope"), "field")["state"] == "UNKNOWN"
    service.submit(req("k2"), "field")
    assert service.cancel(ref("k2"), "someone-else")["state"] == "CONFLICT"
    assert bench.store.get("k2").state == "ACCEPTED"


def test_submit_wakes_the_worker(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def only(ctx):
            return {"ok": True}

    worker = bench.start()
    worker.poll_interval = 30.0  # only a wake-up can get the job claimed in time
    time.sleep(0.05)
    JobService(bench.store, worker).submit(req(), "field")
    assert bench.wait("k1", "DONE", timeout=3).result == {"ok": True}


def test_watch_returns_at_once_unless_running(service, bench):
    service.submit(req(), "field")
    began = time.monotonic()
    reply = service.watch(ref(), "field", threading.Event(), max_seconds=10_000)
    assert reply["state"] == "ACCEPTED" and reply["watch_end"] == "state"
    assert time.monotonic() - began < 0.5
    assert service.watch(ref("nope"), "field", threading.Event())["state"] == "UNKNOWN"
    assert service.watch(ref(), "intruder", threading.Event())["state"] == "CONFLICT"


def slow_flow(bench, release: threading.Event):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def slow(ctx):
            release.wait(10)
            return {"ok": True}

    bench.start()


def test_watch_returns_when_the_job_leaves_running(service, bench):
    release = threading.Event()
    slow_flow(bench, release)
    service.submit(req(), "field")
    bench.wait("k1", "RUNNING")
    threading.Timer(0.2, release.set).start()
    began = time.monotonic()
    reply = service.watch(ref(), "field", threading.Event(), max_seconds=1_000_000)
    assert reply["state"] == "DONE" and reply["result"] == {"ok": True} and reply["watch_end"] == "state"
    assert 0.15 < time.monotonic() - began < 3


def test_watch_returns_at_max_seconds(service, bench):
    release = threading.Event()
    slow_flow(bench, release)
    service.submit(req(), "field")
    bench.wait("k1", "RUNNING")
    began = time.monotonic()
    reply = service.watch(ref(), "field", threading.Event(), max_seconds=600)  # 0.3 s real at 2000x
    assert reply["state"] == "RUNNING" and reply["watch_end"] == "timeout"
    assert 0.25 < time.monotonic() - began < 2
    release.set()


def test_older_watch_returns_when_a_newer_one_starts(service, bench):
    release = threading.Event()
    slow_flow(bench, release)
    service.submit(req(), "field")
    bench.wait("k1", "RUNNING")
    replies = []
    old = threading.Thread(target=lambda: replies.append(
        service.watch(ref(), "field", threading.Event(), max_seconds=1_000_000)))
    old.start()
    time.sleep(0.1)
    new = threading.Thread(target=lambda: replies.append(
        service.watch(ref(), "field", threading.Event(), max_seconds=1_000_000)))
    new.start()
    old.join(3)
    assert not old.is_alive() and replies[0]["watch_end"] == "superseded"
    assert service.open_watches() == 1
    release.set()
    new.join(5)
    assert replies[1]["state"] == "DONE" and service.open_watches() == 0


def test_watch_stops_when_cancel_event_is_set(service, bench):
    release = threading.Event()
    slow_flow(bench, release)
    service.submit(req(), "field")
    bench.wait("k1", "RUNNING")
    cancel = threading.Event()
    threading.Timer(0.1, cancel.set).start()
    reply = service.watch(ref(), "field", cancel, max_seconds=1_000_000)
    assert reply["watch_end"] == "cancelled" and reply["state"] == "RUNNING"
    release.set()


def test_store_failure_is_an_error_reply_not_an_exception(service, bench):
    service.submit(req(), "field")
    bench.store.close()
    for call in (lambda: service.submit(req("k9"), "field"), lambda: service.status(ref(), "field"),
                 lambda: service.cancel(ref(), "field"),
                 lambda: service.watch(ref(), "field", threading.Event())):
        reply = call()
        assert reply["state"] == "ERROR" and reply["retryable"] is True
        assert reply["error_type"] == "ProgrammingError"


def test_replies_carry_the_fraction_of_the_workflow_finished(bench):
    """Status replies and the live view must describe progress the same way."""
    gate = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def one(ctx):
            return 1

        @step
        def two(ctx):
            gate.wait(5)
            return 2

    service = JobService(bench.store, bench.start())
    assert service.submit(req(), "field")["fraction"] == 0.0
    deadline = time.monotonic() + 5
    while (reply := service.status(ref(), "field"))["step"] != "two":
        assert time.monotonic() < deadline, reply
        time.sleep(0.005)
    assert reply["fraction"] == 0.5
    gate.set()
    bench.wait("k1", "DONE")
    assert service.status(ref(), "field")["fraction"] == 1.0
    assert service.cancel(ref(), "field")["fraction"] == 1.0
