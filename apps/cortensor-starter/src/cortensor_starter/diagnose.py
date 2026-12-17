"""Why a turn stopped: read the cause OpenMinion recorded but did not return.

When OpenMinion's closure judge (its "is the task done?" call) fails, the run returns only
"[act] closure judgment unavailable; turn marked unverified and stopped" (openminion#1021).
The cause is written to the brain's session store as a `brain.closure_gate.failed` event.
On Portal, on 2026-12-15, it was the provider's own error:
"PROVIDER_ERROR: openai request failed with HTTP 502: Model tool arguments do not match the
advertised schema."

This reads that store read-only. It is best-effort: OpenMinion 0.1.26's layout, and an empty
answer when the store or the table is not there.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .paths import StarterPaths

FAILURE_EVENTS = ("brain.closure_gate.failed",)


def sessions_db(paths: StarterPaths) -> Path:
    return paths.openminion_home / ".openminion" / "state" / "brain" / "sessions.db"


def closure_gate_errors(db: Path, session_id: str, since: str) -> list[str]:
    """Distinct closure-judge errors recorded for a session since an ISO-8601 UTC time."""
    if not session_id or not db.is_file():
        return []
    placeholders = ", ".join("?" for _ in FAILURE_EVENTS)
    query = (
        "select payload_json from session_events "
        f"where event_type in ({placeholders}) and timestamp >= ? "
        "and (session_id = ? or session_id like ?) order by timestamp"
    )
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(query, (*FAILURE_EVENTS, since, session_id, f"{session_id}::%")).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []
    errors: list[str] = []
    for (payload,) in rows:
        try:
            error = str(json.loads(payload or "{}").get("error", "")).strip()
        except (ValueError, AttributeError):
            continue
        if error and error not in errors:
            errors.append(error)
    return errors


def is_portal_schema_502(cause: str) -> bool:
    """The Portal answer every closure judge call got on 2026-12-15."""
    return "HTTP 502" in cause and "advertised schema" in cause


GATEWAY_LOGGER = "openminion.gateway"  # OpenMinion logs as openminion.gateway.<profile>


class _FailedTurnIds(logging.Handler):
    """Catches OpenMinion's "gateway turn failed ... run_id=%s request_id=%s" warning.

    A failed turn raises an error whose details carry only the provider's request id, so this
    log line is the one place OpenMinion's own run and request ids for that turn appear.
    """

    def __init__(self, found: dict[str, tuple[str, str]]) -> None:
        super().__init__(level=logging.WARNING)
        self.found = found

    def emit(self, record: logging.LogRecord) -> None:
        args = record.args
        if str(record.msg).startswith("gateway turn failed") and isinstance(args, tuple) and len(args) >= 5:
            self.found[str(args[2])] = (str(args[3] or ""), str(args[4] or ""))


@contextmanager
def failed_turn_ids(found: dict[str, tuple[str, str]]) -> Iterator[None]:
    """While open, fills `found` with session id -> (run id, request id) for each failed turn."""
    handler = _FailedTurnIds(found)
    logger = logging.getLogger(GATEWAY_LOGGER)
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)
