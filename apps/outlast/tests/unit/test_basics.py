from __future__ import annotations

import random
import sqlite3
import time

import pytest

from outlast.backoff import Backoff
from outlast.clock import Clock
from outlast.errors import Reject, Transient, classify
from outlast.hashing import canonical_json, input_sha256


def test_clock_speed_one_is_wall_time():
    assert abs(Clock(1).now() - time.time()) < 0.5


def test_clock_speed_600_runs_600_seconds_per_real_second():
    clock = Clock(600)
    start = clock.now()
    time.sleep(0.2)
    elapsed = clock.now() - start
    assert 100 < elapsed < 200


def test_two_clocks_with_one_speed_agree():
    assert abs(Clock(600).now() - Clock(600).now()) < 1.0


def test_clock_sleep_is_scaled():
    clock = Clock(100)
    began = time.monotonic()
    clock.sleep(10)  # 0.1 s real
    assert 0.05 < time.monotonic() - began < 0.5
    assert clock.real(10) == pytest.approx(0.1)


def test_clock_speed_comes_from_environment(monkeypatch):
    monkeypatch.setenv("OUTLAST_CLOCK_SPEED", "50")
    assert Clock().speed == 50.0


def test_backoff_stays_in_range_and_reaches_cap():
    rng = random.Random(7)
    backoff = Backoff()
    for failures in range(1, 13):
        ceiling = min(300.0, 5.0 * 2 ** (failures - 1))
        samples = [backoff.delay(failures, rng) for _ in range(200)]
        assert all(0 <= s <= ceiling for s in samples)
        assert max(samples) > ceiling * 0.8
    assert max(backoff.delay(40, rng) for _ in range(200)) <= 300.0


def test_backoff_rejects_zero_failures():
    with pytest.raises(ValueError):
        Backoff().delay(0, random.Random(1))


class ProviderError(Exception):
    pass


class TurnTimeoutError(Exception):
    pass


class AgentOutputValidationError(Exception):
    pass


class SubProvider(ProviderError):
    pass


class Coded(ProviderError):
    """Shaped like openminion.ProviderError: a `code`, and the status inside the text."""

    def __init__(self, code: str, said: str) -> None:
        super().__init__(f"{code}: The configured model provider failed before it could return a decision ({said}).")
        self.code = code


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (Reject("bad pen"), "reject"),
        (Transient("try later"), "transient"),
        (ConnectionError("reset"), "transient"),
        (TimeoutError("slow"), "transient"),
        (sqlite3.OperationalError("database is locked"), "transient"),
        (ProviderError("502"), "transient"),
        (SubProvider("429"), "transient"),
        (TurnTimeoutError("90s"), "transient"),
        (AgentOutputValidationError("not json"), "validation"),
        (ValueError("bug"), "other"),
        (KeyError("bug"), "other"),
        # The provider refused the request itself: the same request cannot do better.
        (Coded("PROVIDER_ERROR", "groq request failed with HTTP 413: Request too large for model"), "fatal"),
        (Coded("PROVIDER_ERROR", "openai request failed with HTTP 400: tools is not supported"), "fatal"),
        (Coded("PROVIDER_ERROR", "openai request failed with HTTP 404: model not found"), "fatal"),
        (Coded("PROVIDER_ERROR", "openai request failed with HTTP 422: bad field"), "fatal"),
        # The provider failed, or was busy: later the same request may pass.
        (Coded("PROVIDER_ERROR", "openai request failed with HTTP 502: bad gateway"), "transient"),
        (Coded("PROVIDER_ERROR", "openai request failed with HTTP 500: HTTP 413 seen upstream"), "transient"),
        (Coded("PROVIDER_ERROR", "openai request failed: connection reset"), "transient"),
        (Coded("RATE_LIMITED", "openai rate limited: HTTP 413 is not what this was"), "transient"),
        (Coded("TIMEOUT", "openai timeout: gateway timeout"), "transient"),
        (Coded("AUTH_ERROR", "openai auth failed: Incorrect API key provided"), "transient"),
    ],
)
def test_classify(exc, kind):
    assert classify(exc) == kind


def test_reject_keeps_its_reason():
    assert Reject("no such pen").reason == "no such pen"


def test_hash_ignores_key_order_and_handles_non_ascii():
    a = input_sha256("m", {"t": "₦4,800 🐔 don die", "pen": 3})
    b = input_sha256("m", {"pen": 3, "t": "₦4,800 🐔 don die"})
    assert a == b
    assert len(a) == 64


def test_hash_depends_on_method_and_input():
    base = input_sha256("m", {"t": "x"})
    assert base != input_sha256("other", {"t": "x"})
    assert base != input_sha256("m", {"t": "y"})


def test_canonical_json_keeps_unicode_and_rejects_nan():
    assert canonical_json({"b": "₦", "a": 1}) == '{"a":1,"b":"₦"}'
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_hash_is_the_same_before_and_after_the_wire_for_keys_that_are_not_strings():
    """JSON turns every key into a string. Sorting must happen after that, or {3: .., 10: ..}
    hashes one way on the sender and another on the worker."""
    import json

    sent = {"deaths_by_pen": {3: 12, 10: 4}, "pair": (1, 2)}
    arrived = json.loads(json.dumps(sent))
    assert canonical_json(sent) == canonical_json(arrived) == '{"deaths_by_pen":{"10":4,"3":12},"pair":[1,2]}'
    assert input_sha256("m", sent) == input_sha256("m", arrived)
