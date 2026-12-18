"""Telegram failures are reported, and retried only where a retry cannot post twice."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

import night_shift.telegram as tg


@pytest.fixture()
def reported(monkeypatch):
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(tg, "RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(tg, "SEND_SECOND_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(tg, "CONFIRM_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(tg, "capture_problem", lambda msg, where, level="error": seen.append(("problem", where)))
    monkeypatch.setattr(tg, "capture_handled", lambda exc, where, level="warning": seen.append((level, where)))
    return seen


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_get_updates_http_error_is_reported_not_swallowed(reported) -> None:
    with _client(lambda r: httpx.Response(409, json={"ok": False, "description": "Conflict"})) as c:
        assert tg.fetch_telegram_updates(bot_token="t", client=c) == []
    assert reported == [("problem", "telegram.py:getUpdates_http")]


def test_get_updates_api_refusal_is_reported(reported) -> None:
    with _client(lambda r: httpx.Response(200, json={"ok": False, "description": "Unauthorized"})) as c:
        assert tg.fetch_telegram_updates(bot_token="t", client=c) == []
    assert reported == [("problem", "telegram.py:getUpdates_api")]


def test_get_updates_reset_is_retried_once_and_still_reported(reported, monkeypatch) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("[Errno 104] Connection reset by peer", request=request)
        return httpx.Response(200, json={"ok": True, "result": [{"update_id": 7}]})

    with _client(handler) as c:
        assert tg.fetch_telegram_updates(bot_token="t", client=c) == [{"update_id": 7}]
    assert calls["n"] == 2
    assert reported == [("warning", "telegram.py:getUpdates_first_try")]

    # Without a client of its own the poll keeps one open: five reads, one client, one connection to reset.
    built: list[httpx.Client] = []
    real_client = httpx.Client

    def build(**kwargs) -> httpx.Client:
        assert kwargs["limits"].keepalive_expiry > 10.0  # longer than the 10 s between reads
        built.append(real_client(transport=httpx.MockTransport(handler)))
        return built[-1]

    monkeypatch.setattr(tg, "_poll_client", None)
    monkeypatch.setattr(tg.httpx, "Client", build)
    for _ in range(5):
        assert tg.fetch_telegram_updates(bot_token="t") == [{"update_id": 7}]
    assert len(built) == 1 and not built[0].is_closed


def test_get_updates_failing_twice_is_an_error(reported) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[Errno 101] Network is unreachable", request=request)

    with _client(handler) as c:
        assert tg.fetch_telegram_updates(bot_token="t", client=c) == []
    assert reported == [("warning", "telegram.py:getUpdates_first_try"), ("error", "telegram.py:getUpdates")]


def test_send_is_retried_when_no_connection_was_made(reported) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("[Errno 101] Network is unreachable", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})

    with _client(handler) as c:
        res = tg.send_telegram_message("hi", bot_token="t", chat_id="1", client=c)
    assert res.ok and res.message_id == 5 and calls["n"] == 2


PAGE_8_DEC = (Path(__file__).resolve().parent.parent / "fixtures" / "telegram_channel_page_2026-12-08.html").read_text(encoding="utf-8")
REPORT_8_DEC = (
    "Cortensor Night Shift — 2026-12-08\n- Chain: 3224493 blocks, 37635 tx today.\n- Block time: 4.26s avg.\n"
    "- Nodes: 19 active / 36 registered.\n"
    "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered.\n"
    "What changed since yesterday: active nodes unchanged, tx today -744, blocks +18812.\n"
    "Incidents: None in the last 24 hours."
)


def _lost_answer_client(page_html: str | None, posts: list[str], *, lose_first: bool = True) -> httpx.Client:
    """sendMessage whose first answer is lost after sending; getChat and t.me/s/ as recorded."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sendMessage"):
            posts.append(url)
            if lose_first and len(posts) == 1:
                raise httpx.ReadTimeout("timed out", request=request)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 13}})
        if "/getChat" in url:
            if page_html is None:
                return httpx.Response(200, json={"ok": True, "result": {"id": -1, "type": "channel"}})
            return httpx.Response(200, json={"ok": True, "result": {"username": "example_channel"}})
        if url == "https://t.me/s/example_channel":
            return httpx.Response(200, text=page_html or "")
        return httpx.Response(404)

    return _client(handler)


def test_the_real_channel_page_shows_the_8_dec_report_as_post_11() -> None:
    with _lost_answer_client(PAGE_8_DEC, []) as c:
        assert tg.find_in_public_channel(c, "t", "-100", REPORT_8_DEC) == 11
        assert tg.find_in_public_channel(c, "t", "-100", REPORT_8_DEC.replace("2026-12-08", "2026-12-09")) is None


def test_a_lost_answer_for_a_posted_message_is_confirmed_on_the_channel_not_resent(reported) -> None:
    posts: list[str] = []
    with _lost_answer_client(PAGE_8_DEC, posts) as c:
        res = tg.send_telegram_message(REPORT_8_DEC, bot_token="t", chat_id="-100", client=c)
    assert res.ok and res.status == "sent_confirmed_in_channel" and res.message_id == 11
    assert len(posts) == 1
    assert reported == [("warning", "telegram.py:sendMessage_answer_lost")]


def test_a_lost_answer_for_a_message_not_on_the_channel_is_sent_again(reported) -> None:
    posts: list[str] = []
    text = REPORT_8_DEC.replace("2026-12-08", "2026-12-09")
    with _lost_answer_client(PAGE_8_DEC, posts) as c:
        res = tg.send_telegram_message(text, bot_token="t", chat_id="-100", client=c)
    assert res.ok and res.status == "sent" and res.message_id == 13
    assert len(posts) == 2


def test_a_lost_answer_that_cannot_be_checked_is_unconfirmed_and_not_resent(reported) -> None:
    posts: list[str] = []
    with _lost_answer_client(None, posts) as c:  # getChat: no public username
        res = tg.send_telegram_message(REPORT_8_DEC, bot_token="t", chat_id="-100", client=c)
    assert not res.ok and res.status == "unconfirmed" and len(posts) == 1
    assert reported == [("warning", "telegram.py:sendMessage_answer_lost"), ("problem", "telegram.py:sendMessage_unconfirmed")]


def test_send_refusal_is_reported(reported) -> None:
    with _client(lambda r: httpx.Response(200, json={"ok": False, "description": "Bad Request: chat not found"})) as c:
        res = tg.send_telegram_message("hi", bot_token="t", chat_id="1", client=c)
    assert res.status == "api_error"
    assert reported == [("problem", "telegram.py:sendMessage_api")]


def test_send_tries_a_third_time_when_two_connects_fail(reported) -> None:
    """7 Dec: Telegram dropped SYNs for about 20 s; a longer blip than one retry must not lose the report."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise httpx.ConnectError("[Errno 104] Connection reset by peer", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    with _client(handler) as c:
        res = tg.send_telegram_message("hi", bot_token="t", chat_id="1", client=c)
    assert res.ok and res.message_id == 9 and calls["n"] == 3
    assert reported == [("warning", "telegram.py:sendMessage_first_try")]


def test_send_failing_three_connects_is_an_error(reported) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError("[Errno 101] Network is unreachable", request=request)

    with _client(handler) as c:
        res = tg.send_telegram_message("hi", bot_token="t", chat_id="1", client=c)
    assert not res.ok and calls["n"] == 3
    assert reported == [("warning", "telegram.py:sendMessage_first_try"), ("error", "telegram.py:sendMessage")]


def test_a_lost_photo_answer_is_confirmed_by_its_caption_on_the_channel(reported) -> None:
    posts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sendPhoto"):
            posts.append(url)
            raise httpx.ReadTimeout("timed out", request=request)
        if "/getChat" in url:
            return httpx.Response(200, json={"ok": True, "result": {"username": "example_channel"}})
        return httpx.Response(200, text=PAGE_8_DEC)

    caption = "Cortensor Night Shift \u2014 2026-12-08 \u00b7 last 24 hours of active nodes and block time"
    with _client(handler) as c:
        res = tg.send_telegram_photo(b"png", caption=caption, bot_token="t", chat_id="-100", client=c)
    assert res.ok and res.status == "sent_confirmed_in_channel" and res.message_id == 12 and len(posts) == 1
