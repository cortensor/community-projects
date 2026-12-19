from __future__ import annotations

import json
import sqlite3

import pytest

from outlast.clock import Clock
from outlast.errors import InvalidTransition, UnknownJob
from outlast.hashing import input_sha256
from outlast.store import FINAL, STATES, JobStore

W = "worker-1"


@pytest.fixture
def store(tmp_path):
    s = JobStore(tmp_path / "jobs.db", clock=Clock(1))
    yield s
    s.close()


def accept(store, key="k1", text="hello"):
    return store.accept(key, "field", "ledger.ingest", {"text": text})


def running(store, key="k1"):
    accept(store, key)
    assert store.claim_due(W, 10, 60) == [key]
    return key


def retry_wait(store, key="k1"):
    running(store, key)
    store.step_begin(key, W, 0, "read")
    assert store.step_failed(key, W, 0, kind="transient", error={"type": "X"}, to_state="RETRY_WAIT",
                             next_run_at=store.clock.now())
    return key


def parked(store, key="k1"):
    running(store, key)
    store.step_begin(key, W, 0, "approve")
    assert store.step_parked(key, W, 0, digest="d1", prompt={"ask": "ok?"})
    return key


def dead(store, key="k1"):
    running(store, key)
    store.step_begin(key, W, 0, "read")
    assert store.step_failed(key, W, 0, kind="other", error={"type": "X"}, to_state="DEAD")
    return key


def done(store, key="k1"):
    running(store, key)
    store.step_begin(key, W, 0, "only")
    with store.tx() as conn:
        assert store.step_commit(conn, key, W, 0, {"ok": True}, last=True)
    return key


def state(store, key="k1"):
    return store.get(key).state


# ---- allowed moves, one per row of the spec's table -------------------------------------

def test_new_job_is_accepted(store):
    result = accept(store)
    assert result.created and not result.conflict
    assert result.job.state == "ACCEPTED" and result.job.cursor == 0


def test_accepted_to_running(store):
    running(store)
    job = store.get("k1")
    assert job.state == "RUNNING" and job.lease_owner == W and job.lease_until > store.clock.now()


def test_running_to_retry_wait_and_back(store):
    retry_wait(store)
    assert state(store) == "RETRY_WAIT"
    assert store.claim_due(W, 10, 60) == ["k1"]
    assert state(store) == "RUNNING"


def test_running_to_waiting_approval_and_back_on_approve(store):
    parked(store)
    assert state(store) == "WAITING_APPROVAL"
    assert store.claim_due(W, 10, 60) == []  # nothing to run until someone decides
    [approval] = store.pending_approvals()
    assert approval.prompt == {"ask": "ok?"}
    store.decide(approval.approval_id, True, "owner")
    assert state(store) == "WAITING_APPROVAL"
    assert store.claim_due(W, 10, 60) == ["k1"]
    assert state(store) == "RUNNING"
    assert store.approval_state("k1", "d1") == "APPROVED"


def test_running_to_done_stores_result(store):
    done(store)
    job = store.get("k1")
    assert job.state == "DONE" and job.result == {"ok": True} and job.lease_owner is None


def test_running_to_rejected(store):
    running(store)
    store.step_begin("k1", W, 0, "validate")
    store.step_failed("k1", W, 0, kind="reject", error={"reason": "no such pen"}, to_state="REJECTED")
    job = store.get("k1")
    assert job.state == "REJECTED" and job.error == {"reason": "no such pen"}


def test_decide_denied_rejects(store):
    parked(store)
    [approval] = store.pending_approvals()
    job = store.decide(approval.approval_id, False, "owner")
    assert job.state == "REJECTED" and job.error["reason"] == "denied"
    assert store.pending_approvals() == []


def test_decide_twice_is_noop(store):
    parked(store)
    [approval] = store.pending_approvals()
    store.decide(approval.approval_id, True, "owner")
    job = store.decide(approval.approval_id, False, "someone-else")
    assert job.state == "WAITING_APPROVAL"
    assert store.approval_state("k1", "d1") == "APPROVED"


def test_decide_unknown_approval_raises(store):
    with pytest.raises(UnknownJob):
        store.decide("nope", True, "owner")


@pytest.mark.parametrize("build", [accept, running, retry_wait, parked, dead])
def test_cancel_from_each_non_final_state(store, build):
    build(store)
    job = store.cancel("k1")
    assert job.state == "CANCELLED" and job.lease_owner is None and job.next_run_at is None


def test_running_and_retry_wait_to_dead(store):
    dead(store, "a")
    assert state(store, "a") == "DEAD"
    retry_wait(store, "b")
    store.mark_dead("b", {"type": "GaveUp"})
    assert state(store, "b") == "DEAD"


def test_requeue_dead_to_accepted(store):
    dead(store)
    job = store.requeue("k1")
    assert job.state == "ACCEPTED" and job.error is None
    assert store.claim_due(W, 10, 60) == ["k1"]


# ---- moves that must not happen ----------------------------------------------------------

@pytest.mark.parametrize("build", [accept, running, retry_wait, parked, done])
def test_requeue_only_from_dead(store, build):
    build(store)
    with pytest.raises(InvalidTransition):
        store.requeue("k1")


def test_final_states_do_not_move(store):
    done(store, "d")
    assert store.cancel("d").state == "DONE"
    with pytest.raises(InvalidTransition):
        store.mark_dead("d", {"type": "X"})
    assert store.claim_due(W, 10, 60) == []
    assert FINAL == {"DONE", "REJECTED", "CANCELLED"}
    assert set(STATES) == {"ACCEPTED", "RUNNING", "RETRY_WAIT", "WAITING_APPROVAL", "DONE",
                           "REJECTED", "CANCELLED", "DEAD"}


def test_commit_after_cancel_is_refused(store):
    running(store)
    store.step_begin("k1", W, 0, "only")
    store.cancel("k1")
    with pytest.raises(sqlite3.Error), store.tx() as conn:
        assert store.step_commit(conn, "k1", W, 0, {"ok": True}, last=True) is False
        raise sqlite3.OperationalError("caller rolls back")
    assert state(store) == "CANCELLED" and store.get("k1").result is None


def test_another_owner_cannot_commit(store):
    running(store)
    store.step_begin("k1", W, 0, "only")
    with store.tx() as conn:
        assert store.step_commit(conn, "k1", "intruder", 0, {"ok": True}, last=True) is False
    assert state(store) == "RUNNING"


def test_unknown_job_operations(store):
    assert store.get("missing") is None and store.snapshot("missing") is None
    with pytest.raises(UnknownJob):
        store.cancel("missing")
    with pytest.raises(UnknownJob):
        store.requeue("missing")


# ---- accept ------------------------------------------------------------------------------

def test_accept_is_idempotent_and_detects_conflict(store):
    first = accept(store, text="12 birds die")
    again = accept(store, text="12 birds die")
    assert first.created and not again.created and not again.conflict
    other_input = accept(store, text="13 birds die")
    assert other_input.conflict and not other_input.created
    other_sender = store.accept("k1", "someone-else", "ledger.ingest", {"text": "12 birds die"})
    assert other_sender.conflict
    assert store.get("k1").input == {"text": "12 birds die"} and store.get("k1").sender == "field"
    assert len(store.list_jobs()) == 1


def test_accept_non_ascii_hash_matches_sender_side(store):
    payload = {"text": "12 birds die for pen 3 ₦4,800 🐔"}
    job = store.accept("k1", "field", "ledger.ingest", payload).job
    assert job.input_sha256 == input_sha256("ledger.ingest", payload)
    assert store.get("k1").input == payload


@pytest.mark.parametrize("bad", ["", "x" * 201, "a\nb", "a\x00b", 7, None])
def test_bad_job_keys_are_refused(store, bad):
    with pytest.raises(ValueError):
        store.accept(bad, "field", "m", {})


def test_input_must_be_a_json_object(store):
    with pytest.raises(ValueError):
        store.accept("k", "field", "m", ["not", "a", "dict"])
    with pytest.raises(ValueError):
        store.accept("k", "field", "m", {"when": object()})


# ---- steps, requeue, claiming ------------------------------------------------------------

def test_step_begin_counts_attempts(store):
    running(store)
    assert store.step_begin("k1", W, 0, "read").attempts == 1
    store.step_failed("k1", W, 0, kind="transient", error={"type": "X"}, to_state="RETRY_WAIT",
                      next_run_at=store.clock.now())
    store.claim_due(W, 10, 60)
    assert store.step_begin("k1", W, 0, "read").attempts == 2
    [row] = store.steps("k1")
    assert row.name == "read" and row.state == "RUNNING" and row.last_error == {"type": "X"}


def test_park_gives_the_attempt_back(store):
    parked(store)
    [row] = store.steps("k1")
    assert row.attempts == 0


def test_requeue_resets_only_unfinished_steps(store):
    running(store)
    store.step_begin("k1", W, 0, "read")
    with store.tx() as conn:
        store.step_commit(conn, "k1", W, 0, {"n": 1}, last=False)
    for _ in range(3):
        store.step_begin("k1", W, 1, "second")
        store.step_failed("k1", W, 1, kind="other", error={"type": "X"}, to_state="RETRY_WAIT",
                          next_run_at=store.clock.now())
        store.claim_due(W, 10, 60)
    store.step_begin("k1", W, 1, "second")
    store.step_failed("k1", W, 1, kind="other", error={"type": "X"}, to_state="DEAD")
    store.requeue("k1")
    first, second = store.steps("k1")
    assert (first.state, first.attempts, first.output) == ("DONE", 1, {"n": 1})
    assert (second.attempts, second.other_failures) == (0, 0)
    assert store.get("k1").cursor == 1


def test_claim_respects_due_time_limit_and_order(store):
    for key in ("a", "b", "c"):
        accept(store, key)
    assert store.claim_due(W, 2, 60) == ["a", "b"]
    assert store.claim_due(W, 2, 60) == ["c"]
    retry = "r"
    accept(store, retry)
    store.claim_due(W, 10, 60)
    store.step_begin(retry, W, 0, "s")
    store.step_failed(retry, W, 0, kind="transient", error={}, to_state="RETRY_WAIT",
                      next_run_at=store.clock.now() + 100)
    assert store.claim_due(W, 10, 60) == []


def test_claim_due_far_future_is_claimed(store):
    """A due time further ahead than any backoff could set means the clock moved back."""
    retry_wait(store)
    with store.tx() as conn:
        conn.execute("UPDATE jobs SET next_run_at = ? WHERE job_key = 'k1'", (store.clock.now() + 4000,))
    assert store.claim_due(W, 10, 60, far_future=700) == ["k1"]


def test_void_foreign_leases(store):
    running(store, "mine")
    accept(store, "theirs")
    store.claim_due("old-worker", 10, 60)
    store.step_begin("theirs", "old-worker", 0, "read")
    assert store.void_foreign_leases(W) == ["theirs"]
    job = store.get("theirs")
    assert job.state == "RETRY_WAIT" and job.lease_owner is None and job.next_run_at <= store.clock.now()
    assert store.get("mine").state == "RUNNING"
    [row] = store.steps("theirs")
    assert row.last_error["type"] == "WorkerLost" and row.attempts == 1


def test_heartbeat_records_that_the_worker_instance_is_alive(store):
    """`lease_until` is for an operator to see when a worker was last alive. Nothing times
    out on it: a dead worker's jobs are recovered when the next one starts."""
    running(store)
    accept(store, "k2")
    assert store.claim_due(f"{W}:claim-2", 10, 60) == ["k2"]
    before = store.get("k1").lease_until
    store.heartbeat(W, 600)
    assert store.get("k1").lease_until > before + 100
    assert store.get("k2").lease_until > before + 100  # every claim of the instance


# ---- durability settings, events, snapshot ----------------------------------------------

def test_pragmas(store):
    conn = store.connection()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2


def test_survives_reopen(tmp_path):
    first = JobStore(tmp_path / "jobs.db")
    first.accept("k1", "field", "m", {"text": "x"})
    first.close()
    second = JobStore(tmp_path / "jobs.db")
    assert second.get("k1").state == "ACCEPTED"
    second.close()


def test_events_have_no_input_text(store):
    store.accept("k1", "field", "ledger.ingest", {"text": "MARKER-9f3 12 birds"})
    store.accept("k1", "field", "ledger.ingest", {"text": "MARKER-9f3 other"})
    done_key = "k2"
    store.accept(done_key, "field", "ledger.ingest", {"text": "MARKER-9f3"})
    store.claim_due(W, 10, 60)
    store.step_begin("k1", W, 0, "read")
    store.step_failed("k1", W, 0, kind="other", error={"type": "ValueError", "message": "MARKER-9f3"},
                      to_state="DEAD")
    kinds = [e.kind for e in store.events()]
    assert {"accepted", "conflict", "claimed", "step_started", "step_failed", "dead"} <= set(kinds)
    raw = store.connection().execute("SELECT group_concat(coalesce(data_json,'')) FROM events").fetchone()[0]
    assert "MARKER-9f3" not in raw
    assert [e.kind for e in store.events(job_key="k2")] == ["accepted", "claimed"]


def test_snapshot_is_the_wire_form(store):
    running(store)
    store.step_begin("k1", W, 0, "read")
    snap = store.snapshot("k1")
    assert snap["state"] == "RUNNING" and snap["job_key"] == "k1" and snap["sender"] == "field"
    assert snap["input_sha256"] == input_sha256("ledger.ingest", {"text": "hello"})
    assert snap["step"] == "read" and snap["attempts"] == 1 and snap["cursor"] == 0
    assert snap["result"] is None and snap["error"] is None
    assert "input" not in snap
    json.dumps(snap)


def test_wait_change_returns_on_change_or_timeout(store):
    import threading
    import time

    job = accept(store).job
    began = time.monotonic()
    same = store.wait_change("k1", job.version, 0.2)
    assert same.version == job.version and time.monotonic() - began >= 0.15
    threading.Timer(0.1, lambda: store.cancel("k1")).start()
    began = time.monotonic()
    changed = store.wait_change("k1", job.version, 5.0)
    assert changed.state == "CANCELLED" and time.monotonic() - began < 2.0


_V1_EFFECTS = """
CREATE TABLE effects (
    effect_key   TEXT PRIMARY KEY,
    job_key      TEXT NOT NULL,
    step         TEXT NOT NULL,
    receipt_json TEXT,
    applied_at   REAL NOT NULL
);
"""


def test_a_store_written_before_effects_were_scoped_to_their_job_is_upgraded(tmp_path):
    import sqlite3

    from outlast.store import SCHEMA_VERSION, JobStore

    path = tmp_path / "jobs.db"
    old = sqlite3.connect(path)
    old.executescript(_V1_EFFECTS)
    old.execute("INSERT INTO effects VALUES ('ledger', 'k1', 'commit', '{\"rows\":1}', 5.0)")
    old.execute("PRAGMA user_version = 1")
    old.commit()
    old.close()

    store = JobStore(path)
    try:
        assert store.effect_receipt("k1", "ledger") == (True, {"rows": 1})
        assert store.effect_receipt("k2", "ledger") == (False, None)
        with store.tx() as conn:
            store.effect_record(conn, "ledger", "k2", "commit", {"rows": 1})  # same key, another job
        assert store.effect_receipt("k2", "ledger") == (True, {"rows": 1})
        assert store.connection().execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 2
    finally:
        store.close()


def test_a_store_written_by_a_newer_outlast_is_refused(tmp_path):
    import sqlite3

    from outlast.errors import OutlastError
    from outlast.store import JobStore

    path = tmp_path / "jobs.db"
    newer = sqlite3.connect(path)
    newer.execute("PRAGMA user_version = 99")
    newer.close()
    with pytest.raises(OutlastError, match="newer"):
        JobStore(path)


# ---- fencing: who may write to a running job -----------------------------------------------

def test_a_step_the_job_has_already_passed_can_be_neither_begun_nor_committed(store):
    running(store)
    store.step_begin("k1", W, 0, "a")
    with store.tx() as conn:
        assert store.step_commit(conn, "k1", W, 0, "first", last=False) is True
    assert store.get("k1").cursor == 1
    assert store.step_begin("k1", W, 0, "a") is None
    with store.tx() as conn:
        assert store.step_commit(conn, "k1", W, 0, "a late copy", last=False) is False
    assert store.steps("k1")[0].output == "first" and store.get("k1").cursor == 1


def test_claims_of_one_worker_instance_are_told_apart(store):
    accept(store, "a")
    assert store.claim_due("inst:claim-1", 10, 60) == ["a"]
    accept(store, "b")
    assert store.claim_due("inst:claim-2", 10, 60) == ["b"]
    store.step_begin("a", "inst:claim-1", 0, "only")
    with store.tx() as conn:  # the right instance, the wrong claim
        assert store.step_commit(conn, "a", "inst:claim-2", 0, {"ok": True}, last=True) is False
    assert store.void_foreign_leases("inst") == []  # both are this instance's
    assert store.void_foreign_leases("another-instance") == ["a", "b"]


def test_claim_due_leaves_out_jobs_the_caller_is_still_busy_with(store):
    accept(store, "a")
    accept(store, "b")
    assert store.claim_due(W, 10, 60, exclude=["a"]) == ["b"]
    assert store.claim_due(W, 10, 60) == ["a"]


def test_mark_dead_by_a_thread_that_no_longer_holds_the_job_changes_nothing(store):
    running(store)
    store.cancel("k1")
    assert store.mark_dead("k1", {"type": "TooLate"}, owner=W).state == "CANCELLED"


def test_defer_hands_a_running_job_back_for_later(store):
    running(store)
    store.step_begin("k1", W, 0, "only")
    assert store.defer("k1", "intruder", store.clock.now() + 30, reason="RuntimeError") is False
    assert store.defer("k1", W, store.clock.now() + 30, reason="RuntimeError") is True
    job = store.get("k1")
    assert job.state == "RETRY_WAIT" and job.lease_owner is None and job.next_run_at > store.clock.now() + 20
    assert store.steps("k1")[0].state == "FAILED" and store.events(job_key="k1")[-1].kind == "deferred"
