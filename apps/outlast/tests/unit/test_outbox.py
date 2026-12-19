from __future__ import annotations

import pytest

from outlast.errors import InputConflict, InputTooLarge, UnknownJob
from outlast.hashing import input_sha256
from outlast.outbox import Outbox


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "outbox.db", sender="farm.field")
    yield box
    box.close()


def test_submit_new_identical_and_different(outbox):
    assert outbox.submit("tg:1:1", "ledger.ingest", {"text": "12 birds ₦"}) is True
    assert outbox.submit("tg:1:1", "ledger.ingest", {"text": "12 birds ₦"}) is False
    with pytest.raises(InputConflict):
        outbox.submit("tg:1:1", "ledger.ingest", {"text": "13 birds"})
    row = outbox.get("tg:1:1")
    assert row.state == "QUEUED" and row.input == {"text": "12 birds ₦"}
    assert row.input_sha256 == input_sha256("ledger.ingest", {"text": "12 birds ₦"})
    assert row.submit_n == 1 and not row.sent
    assert [r.job_key for r in outbox.list()] == ["tg:1:1"]


def test_oversize_input_is_refused_at_once(tmp_path):
    box = Outbox(tmp_path / "o.db", sender="s", max_input_bytes=100)
    with pytest.raises(InputTooLarge):
        box.submit("k", "m", {"text": "x" * 200})
    assert box.get("k") is None
    box.close()


@pytest.mark.parametrize("bad_key", ["", "a\nb", "x" * 201])
def test_bad_keys_and_inputs_are_refused(outbox, bad_key):
    with pytest.raises(ValueError):
        outbox.submit(bad_key, "m", {})
    with pytest.raises(ValueError):
        outbox.submit("k", "m", ["not a dict"])


def test_survives_reopen(tmp_path):
    first = Outbox(tmp_path / "o.db", sender="s")
    first.submit("k", "m", {"a": 1})
    first.close()
    second = Outbox(tmp_path / "o.db", sender="s")
    assert second.get("k").state == "QUEUED" and second.get("k").input == {"a": 1}
    second.close()


def test_cancel_before_anything_was_sent_is_local_and_final(outbox):
    outbox.submit("k", "m", {})
    outbox.cancel("k")
    assert outbox.get("k").state == "CANCELLED"
    with pytest.raises(UnknownJob):
        outbox.cancel("never-submitted")


def test_pragmas(outbox):
    conn = outbox.connection()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2


def test_a_settled_row_is_not_moved_to_another_state(outbox):
    outbox.submit("k1", "m", {"n": 1})
    outbox.cancel("k1")
    assert outbox.update("k1", state="ACCEPTED", next_at=5.0) is False  # a reply that arrived too late
    row = outbox.get("k1")
    assert row.state == "CANCELLED" and row.next_at is None
    assert outbox.update("k1", final_notified=1) is True  # its other fields can still be written
    assert outbox.get("k1").final_notified


def test_take_for_submit_takes_only_a_row_that_is_still_waiting_to_go(outbox):
    outbox.submit("k1", "m", {"n": 1})
    assert outbox.take_for_submit("k1") is True and outbox.get("k1").sent
    assert outbox.take_for_submit("k1") is True  # taking it again for a retry is fine
    outbox.submit("k2", "m", {"n": 2})
    outbox.cancel("k2")
    assert outbox.take_for_submit("k2") is False and not outbox.get("k2").sent


def test_due_treats_a_time_no_backoff_could_have_set_as_now(outbox):
    outbox.submit("k1", "m", {"n": 1})
    outbox.update("k1", next_at=outbox.clock.now() + 10 * 86_400)
    assert outbox.due() == []
    assert [row.job_key for row in outbox.due(far_future=1260.0)] == ["k1"]
