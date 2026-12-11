"""Sentry reporting: which run-log entries are sent, and that nothing is sent without a DSN."""

from __future__ import annotations

import sentry_sdk

from night_shift import observability as obs


def test_classify_event_flags_everything_that_is_not_a_plain_success() -> None:
    assert obs.classify_event("collect", {"ok": True, "error": None}) is None
    assert obs.classify_event("collect", {"ok": False, "error": "http_502"}) == "error"
    assert obs.classify_event("restart", {"reason": "cycle_exception: RuntimeError: boom"}) == "error"
    assert obs.classify_event("report", {"grounding_ok": False}) == "error"
    assert obs.classify_event("hourly_health", {"doctor_ok": False}) == "error"
    assert obs.classify_event("hourly_health", {"doctor_ok": True, "disk_warning": True}) == "warning"
    assert obs.classify_event("incident_draft", {"incident_id": "inc-1"}) == "warning"
    assert obs.classify_event("verifier", {"verdict": "blocked"}) == "warning"
    assert obs.classify_event("verifier", {"verdict": "approved"}) is None
    assert obs.classify_event("memory_consolidate", {"ok": True}) is None
    assert obs.classify_event("memory_consolidate", {"ok": True, "reason_code": "NO_RECENT_ROLLOUT"}) is None
    assert obs.classify_event("memory_consolidate", {"ok": False, "error": "boom"}) == "error"
    assert obs.classify_event("hourly_health", {"doctor_ok": True, "disk_warning": False}) is None


def test_skipped_watch_tick_is_a_warning_with_its_reason(monkeypatch) -> None:
    """11 Dec 2026: the public directory sent bad JSON; the tick is skipped, not the cycle."""
    payload = {"source": "public_directory", "degraded": "all-node-version-summary: JSONDecodeError: x", "watches_skipped": 1}
    assert obs.classify_event("watch_tick", payload) == "warning"
    monkeypatch.setattr(obs, "_ENABLED", True)
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda msg, level=None: sent.append((msg, level)))
    assert obs.report_event("watch_tick", payload) is True
    assert sent == [("watch_tick [public_directory]: skipped: all-node-version-summary: JSONDecodeError: x", "warning")]


def test_report_event_is_silent_without_dsn(monkeypatch) -> None:
    monkeypatch.setattr(obs, "_ENABLED", False)
    sent: list[str] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda msg, level=None: sent.append(msg))
    assert obs.report_event("collect", {"ok": False, "error": "http_502", "source": "explorer"}) is False
    assert sent == []


def test_report_event_sends_failures_with_tags(monkeypatch) -> None:
    monkeypatch.setattr(obs, "_ENABLED", True)
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda msg, level=None: sent.append((msg, level)))
    assert obs.report_event("collect", {"ok": False, "error": "http_502", "source": "explorer"}) is True
    assert obs.report_event("collect", {"ok": True, "source": "explorer"}) is False
    assert sent == [("collect [explorer]: http_502", "error")]


def test_init_sentry_never_starts_inside_tests() -> None:
    assert obs.init_sentry(dsn="https://public@example.invalid/1") is False


FAKE_BOT_TOKEN = "1234567890:AAFakeTokenForTestsOnly_abcdefghijklmn"


def test_events_are_scrubbed_of_tokens_in_urls_and_env_secrets(monkeypatch) -> None:
    """Field case 4 Dec 2026: httpx logged getUpdates URLs, so the bot token rode in breadcrumbs."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key-value-for-tests-1234567890")
    event = {
        "message": "collect [explorer_blocks]: network_error",
        "breadcrumbs": {
            "values": [
                {
                    "category": "httpx",
                    "message": f'HTTP Request: GET https://api.telegram.org/bot{FAKE_BOT_TOKEN}/getUpdates?offset=1 "HTTP/1.1 200 OK"',
                }
            ]
        },
        "exception": {"values": [{"type": "RuntimeError", "value": "auth failed for or-key-value-for-tests-1234567890"}]},
        "extra": {"bare": FAKE_BOT_TOKEN, "count": 3},
    }
    out = obs._before_send(event, None)
    text = str(out)
    assert FAKE_BOT_TOKEN not in text and "AAFakeToken" not in text
    assert "or-key-value-for-tests-1234567890" not in text
    assert "https://api.telegram.org/[Filtered]/getUpdates" in text
    assert out["extra"]["count"] == 3
    assert out["message"] == "collect [explorer_blocks]: network_error"


def test_init_sentry_drops_frame_variables_and_quiets_url_logging(monkeypatch) -> None:
    import logging

    captured: dict = {}
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(obs, "_ENABLED", False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: captured.update(kw))
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.INFO)
    try:
        assert obs.init_sentry(dsn="https://public@example.invalid/1") is True
    finally:
        monkeypatch.setattr(obs, "_ENABLED", False)
    assert captured["include_local_variables"] is False
    assert captured["before_send"] is obs._before_send
    assert captured["before_breadcrumb"] is obs._before_breadcrumb
    assert logging.getLogger("httpx").level == logging.WARNING


def test_undelivered_report_is_an_error_unless_telegram_is_not_configured() -> None:
    assert obs.classify_event("report", {"grounding_ok": True, "delivered": True, "delivery_status": "sent"}) is None
    assert obs.classify_event("report", {"grounding_ok": True, "delivered": False, "delivery_status": "api_error"}) == "error"
    assert obs.classify_event("report", {"grounding_ok": True, "delivered": False, "delivery_status": "not_sent"}) == "error"
    assert obs.classify_event("report", {"grounding_ok": True, "delivered": False, "delivery_status": "skipped_unconfigured"}) is None


def test_portal_compare_echo_from_openminion_is_dropped_but_other_gateway_failures_are_not() -> None:
    echo = {"logentry": {"message": "gateway turn failed channel=console target=api-user session_id=morning-2026-12-05-portal run_id=x error="}}
    other = {"logentry": {"message": "gateway turn failed channel=console target=api-user session_id=morning-2026-12-05 run_id=x error="}}
    assert obs.is_portal_compare_echo(echo) is True
    assert obs.is_portal_compare_echo(other) is False
    assert obs._before_send(echo, None) is None
    assert obs._before_send(other, None) is not None



def test_portal_echo_filter_drops_the_real_sdk_log_event_and_keeps_others() -> None:
    """End to end through sentry_sdk's logging integration, as on the VM on 6 Dec: the SDK puts
    the format string in logentry.message and the rendered line in logentry.formatted."""
    import logging

    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.transport import Transport

    from night_shift.observability import _before_send

    sent: list[dict] = []

    class Capture(Transport):
        def capture_envelope(self, envelope):  # noqa: ANN001
            for item in envelope.items:
                if item.type == "event":
                    sent.append(item.payload.json)

    sentry_sdk.init(
        dsn="https://key@o0.ingest.sentry.io/0",
        transport=Capture,
        before_send=_before_send,
        integrations=[LoggingIntegration(level=logging.INFO, event_level=logging.WARNING)],
        default_integrations=False,
    )
    try:
        log = logging.getLogger("openminion.gateway.night-shift")
        fmt = "gateway turn failed channel=%s target=%s session_id=%s run_id=%s request_id=%s error=%s"
        log.warning(fmt, "console", "api-user", "morning-2026-12-06-portal", "r1", "q1", "")
        log.warning(fmt, "console", "api-user", "morning-2026-12-06", "r2", "q2", "boom")
        sentry_sdk.flush(2)
    finally:
        sentry_sdk.init(dsn=None)
    titles = [e["logentry"]["formatted"] for e in sent]
    assert len(titles) == 1 and "session_id=morning-2026-12-06 " in titles[0]


def test_handled_errors_are_grouped_by_catch_site(monkeypatch):
    """A first try the retry recovered must not share an issue with a retry that also failed."""
    import contextlib

    from night_shift import observability as obs

    captured = []

    class Scope:
        def __init__(self):
            self.tags, self.fingerprint, self.level = {}, None, None

        def set_tag(self, k, v):
            self.tags[k] = v

        def set_level(self, level):
            self.level = level

    class FakeSdk:
        def __init__(self):
            self.scope = None

        @contextlib.contextmanager
        def new_scope(self):
            self.scope = Scope()
            yield self.scope

        def capture_exception(self, exc):
            captured.append((self.scope.tags["caught_at"], self.scope.level, tuple(self.scope.fingerprint)))

    monkeypatch.setattr(obs, "sentry_sdk", FakeSdk())
    monkeypatch.setattr(obs, "_ENABLED", True)
    err = ConnectionResetError(104, "Connection reset by peer")
    obs.capture_handled(err, "telegram.py:getUpdates_first_try")
    obs.capture_handled(err, "telegram.py:getUpdates", level="error")
    assert captured[0][2] != captured[1][2]
    assert captured[1] == ("telegram.py:getUpdates", "error", ("night-shift", "handled", "telegram.py:getUpdates", "ConnectionResetError"))
