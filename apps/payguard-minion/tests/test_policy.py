"""Deterministic policy tests — no model, no network."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["PAYGUARD_ALLOWLIST"] = (
    "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT")
import app  # noqa: E402

GOOD = "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT"
BAD = "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF"


def test_small_allowlisted_payment_allowed():
    v = app.policy_check(GOOD, 1.0)
    assert v["allowed"] is True
    assert v["needs_human_approval"] is False


def test_over_limit_blocked():
    v = app.policy_check(GOOD, 50.0)
    assert v["allowed"] is False
    assert any("per-payment" in r for r in v["reasons"])


def test_non_allowlist_blocked():
    v = app.policy_check(BAD, 1.0)
    assert v["allowed"] is False
    assert any("allowlist" in r for r in v["reasons"])


def test_invalid_address_and_amount_blocked():
    assert app.policy_check("not-an-address", 1.0)["allowed"] is False
    assert app.policy_check(GOOD, 0)["allowed"] is False
    assert app.policy_check(GOOD, -3)["allowed"] is False
