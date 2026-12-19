"""SQLite connections: one per thread, closed only by their own thread or after it ends.

Python's sqlite3 crashes the whole process (a segmentation fault, not an exception) when
one thread closes a connection while another thread is inside a call on it. That happened
here: a worker's job thread was still committing a step when the store was closed.
"""

from __future__ import annotations

import os
import sqlite3
import threading

import pytest

from outlast.outbox import Outbox
from outlast.store import JobStore


def open_files() -> int:
    return len(os.listdir("/dev/fd"))


def make_store(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    store.accept("k1", "field", "wf", {"a": 1})
    return store, lambda: store.get("k1"), "job store is closed"


def make_outbox(tmp_path):
    outbox = Outbox(tmp_path / "outbox.db", sender="field")
    outbox.submit("k1", "wf", {"a": 1})
    return outbox, lambda: outbox.get("k1"), "outbox is closed"


@pytest.fixture(params=[make_store, make_outbox], ids=["store", "outbox"])
def db(request, tmp_path):
    thing, read, closed_message = request.param(tmp_path)
    yield thing, read, closed_message
    thing.close()


def run_in_thread(fn) -> None:
    thread = threading.Thread(target=fn)
    thread.start()
    thread.join()


def test_connections_of_finished_threads_are_closed(db):
    """A server handles each request on a fresh thread. Their connections must not pile up."""
    thing, read, _ = db
    for _ in range(5):
        run_in_thread(read)
    before = open_files()
    for _ in range(80):
        run_in_thread(read)
    assert open_files() - before <= 6


def test_close_leaves_a_transaction_another_thread_is_running_alone(db, tmp_path):
    thing, read, closed_message = db
    in_tx, closed, done = threading.Event(), threading.Event(), threading.Event()
    seen: dict = {}

    def work() -> None:
        try:
            with thing.tx() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS t (x)")
                in_tx.set()
                closed.wait(5)
                conn.execute("INSERT INTO t VALUES (1)")  # still this thread's connection
            seen["committed"] = True
            read()
        except sqlite3.ProgrammingError as exc:
            seen["after"] = str(exc)
        except Exception as exc:
            seen["error"] = repr(exc)
        done.set()

    threading.Thread(target=work, daemon=True).start()
    assert in_tx.wait(5)
    thing.close()  # from this thread, while the other is inside its transaction
    closed.set()
    assert done.wait(5)
    assert seen == {"committed": True, "after": closed_message}
    check = sqlite3.connect(thing.path)
    assert check.execute("SELECT count(*) FROM t").fetchone()[0] == 1
    check.close()


def test_use_after_close_is_an_error_not_a_reopen(db):
    thing, read, closed_message = db
    thing.close()
    with pytest.raises(sqlite3.ProgrammingError, match=closed_message):
        read()
    thing.close()  # closing twice is harmless
