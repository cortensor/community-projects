"""One SQLite connection per thread, for a database file shared by many threads.

Two rules, both learned the hard way:

  - A connection is closed only by its own thread, or after that thread has ended. Python's
    sqlite3 crashes the process when one thread closes a connection that another thread is
    inside a call on.
  - Connections of threads that have ended are closed when the next one is opened. A server
    that handles each request on a fresh thread would otherwise keep one open file per
    request, for ever.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path


class ThreadConnections:
    def __init__(self, path: Path, what: str) -> None:
        self.path = path
        self.what = what  # names the owner in errors: "job store", "outbox"
        self._local = threading.local()
        self._all: list[tuple[sqlite3.Connection, threading.Thread]] = []
        self._lock = threading.Lock()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def get(self) -> sqlite3.Connection:
        """This thread's connection (WAL, synchronous=FULL, 30 s busy timeout)."""
        conn = getattr(self._local, "conn", None)
        if self._closed:
            if conn is not None and conn.in_transaction:
                return conn  # a transaction in flight when the owner closed may finish
            if conn is not None:
                self._local.conn = None
                self._close_one(conn)
                with self._lock:
                    self._all = [(c, t) for c, t in self._all if c is not conn]
            raise sqlite3.ProgrammingError(f"{self.what} is closed")
        if conn is None:
            conn = sqlite3.connect(
                self.path, timeout=30.0, isolation_level=None, check_same_thread=False
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.execute("PRAGMA busy_timeout = 30000")
            self._local.conn = conn
            with self._lock:
                self._reap(also=None)
                self._all.append((conn, threading.current_thread()))
        return conn

    def close(self) -> None:
        """Refuse new use. Close this thread's connection and those of ended threads; a
        connection another live thread holds is closed by that thread on its next use."""
        self._closed = True
        with self._lock:
            self._reap(also=threading.current_thread())
        self._local.conn = None

    def open_count(self) -> int:
        with self._lock:
            return len(self._all)

    def _reap(self, also: threading.Thread | None) -> None:
        keep = []
        for conn, thread in self._all:
            if thread is also or not thread.is_alive():
                self._close_one(conn)
            else:
                keep.append((conn, thread))
        self._all = keep

    @staticmethod
    def _close_one(conn: sqlite3.Connection) -> None:
        try:
            conn.close()
        except sqlite3.Error:
            pass
