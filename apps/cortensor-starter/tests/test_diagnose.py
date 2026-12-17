"""The cause of a stopped turn, read from OpenMinion's session store."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import asdict
from pathlib import Path

from cortensor_starter import diagnose
from cortensor_starter.receipts import Receipt, from_exception, render

# What OpenMinion 0.1.26 recorded for both Portal attempts on 2026-12-15.
PORTAL_502 = (
    "PROVIDER_ERROR: openai request failed with HTTP 502: Model tool arguments do not match the advertised schema."
)


def make_store(path: Path, rows: list[tuple[str, str, str, dict]]) -> Path:
    con = sqlite3.connect(path)
    con.execute(
        "create table session_events (event_id text, session_id text, seq integer, timestamp text, "
        "event_type text, payload_json text)"
    )
    for i, (session, ts, kind, payload) in enumerate(rows):
        con.execute(
            "insert into session_events values (?, ?, ?, ?, ?, ?)", (f"e{i}", session, i, ts, kind, json.dumps(payload))
        )
    con.commit()
    con.close()
    return path


def test_the_judges_error_is_found_for_this_session_and_turn(tmp_path: Path):
    thread = "explain-abc::conv:explain-abc:75a36fa8"
    db = make_store(
        tmp_path / "sessions.db",
        [
            (thread, "2026-12-15T07:10:00+00:00", "brain.closure_gate.failed", {"error": "an older turn"}),
            (thread, "2026-12-15T07:25:04+00:00", "brain.closure_gate.invalid_structured_output", {"error": "x"}),
            (thread, "2026-12-15T07:25:04+00:00", "brain.closure_gate.failed", {"error": PORTAL_502}),
            (thread, "2026-12-15T07:26:00+00:00", "brain.closure_gate.failed", {"error": PORTAL_502}),
            ("explain-other::conv:x", "2026-12-15T07:30:00+00:00", "brain.closure_gate.failed", {"error": "not ours"}),
        ],
    )
    assert diagnose.closure_gate_errors(db, "explain-abc", "2026-12-15T07:16:01+00:00") == [PORTAL_502]
    assert diagnose.is_portal_schema_502(PORTAL_502)
    assert not diagnose.is_portal_schema_502("PROVIDER_ERROR: openai request failed with HTTP 504")


def test_a_missing_store_or_table_gives_no_cause(tmp_path: Path):
    assert diagnose.closure_gate_errors(tmp_path / "absent.db", "explain-abc", "2026-12-15") == []
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    assert diagnose.closure_gate_errors(empty, "explain-abc", "2026-12-15") == []
    assert diagnose.closure_gate_errors(empty, "", "2026-12-15") == []


class _ProviderError(Exception):
    """Shaped like openminion's ProviderError: a message, a code and a details dict."""

    def __init__(self, message: str, *, code: str, details: dict):
        super().__init__(message)
        self.code = code
        self.details = details


GEMMA4_TIMEOUT = (  # what the Gemma 4 run on Portal raised on Dec 15 2026
    "TIMEOUT: The configured model provider timed out before it could return a decision (openai timeout: "
    "Router pool timed out.). Please retry. Provider request ID: gw-17056169-b27d-4b28-9739-b6a50dd0a9c5."
)


def test_a_failed_run_keeps_openminions_ids_and_portals_gateway_id():
    # OpenMinion (modules/brain/loop/failures.py) puts the PROVIDER's id in details["request_id"]
    # and logs its own run and request ids, as the gateway did for this run.
    exc = _ProviderError(
        GEMMA4_TIMEOUT,
        code="TIMEOUT",
        details={"request_id": "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5", "reason_code": "provider_timeout"},
    )
    found: dict[str, tuple[str, str]] = {}
    logger = logging.getLogger("openminion.gateway.portal")
    level = logger.level
    logger.setLevel(logging.WARNING)
    try:
        with diagnose.failed_turn_ids(found):
            logger.warning(
                "gateway turn failed channel=%s target=%s session_id=%s run_id=%s request_id=%s error=%s",
                "console", "api-user", "explain-87e5652659d8",
                "e83d7da5be0e4d498afb4db590188937", "471fb7f05e654099a64da540cfb7c3f2", exc,
            )
        logger.warning(
            "gateway turn failed channel=%s target=%s session_id=%s run_id=%s request_id=%s error=%s",
            "console", "api-user", "explain-other", "r2", "q2", exc,
        )  # after the turn: not caught
    finally:
        logger.setLevel(level)
    assert found == {"explain-87e5652659d8": ("e83d7da5be0e4d498afb4db590188937", "471fb7f05e654099a64da540cfb7c3f2")}

    receipt = Receipt(command="explain", profile="portal", model="gemma4", outcome="provider_error")
    from_exception(receipt, exc, found["explain-87e5652659d8"])
    assert receipt.provider_request_id == "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5"
    assert (receipt.run_id, receipt.request_id) == ("e83d7da5be0e4d498afb4db590188937", "471fb7f05e654099a64da540cfb7c3f2")
    assert "provider gw-17056169-b27d-4b28-9739-b6a50dd0a9c5" in render(asdict(receipt))


def test_without_details_the_gateway_id_comes_from_the_message():
    receipt = Receipt(command="explain", profile="portal", model="gemma4", outcome="provider_error")
    from_exception(receipt, RuntimeError(GEMMA4_TIMEOUT))
    assert receipt.provider_request_id == "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5"
    assert (receipt.run_id, receipt.request_id) == ("", "")


def test_receipts_show_the_cause():
    text = render({"outcome": "turn_failed", "error": "[act] closure judgment unavailable", "cause": PORTAL_502})
    assert f"  cause: {PORTAL_502}" in text.splitlines()
