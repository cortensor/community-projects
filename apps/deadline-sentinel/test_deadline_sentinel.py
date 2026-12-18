from datetime import datetime, timezone

from deadline_sentinel import Opportunity, build_brief, classify

NOW = datetime(2026, 12, 14, 2, 30, tzinfo=timezone.utc)


def test_critical_window():
    r = classify(Opportunity("A", 100, "2026-12-14T20:00:00+00:00"), NOW)
    assert r["urgency"] == "critical" and r["actionable"]


def test_closed():
    r = classify(Opportunity("B", 100, "2026-12-13T20:00:00+00:00"), NOW)
    assert r["urgency"] == "closed" and not r["actionable"]


def test_fee_blocker():
    r = classify(Opportunity("C", 500000, "2026-12-20T00:00:00+00:00",
                             entry_fee_usd=19), NOW)
    assert not r["actionable"] and r["ev_proxy"] == 0
    assert any("entry fee" in b for b in r["blockers"])


def test_kyc_and_x_blockers():
    r = classify(Opportunity("D", 100, "2026-12-20T00:00:00+00:00",
                             kyc_upfront=True, requires_x_post=True), NOW)
    assert len(r["blockers"]) == 2


def test_brief_sorts_actionable_first():
    brief = build_brief([
        Opportunity("blocked", 9999, "2026-12-15T00:00:00+00:00",
                    entry_fee_usd=50),
        Opportunity("open", 100, "2026-12-25T00:00:00+00:00"),
    ], NOW)
    assert brief["rows"][0]["name"] == "open"
    assert brief["actionable"] == 1


def test_micro_fee_allowed():
    r = classify(Opportunity("E", 100, "2026-12-20T00:00:00+00:00",
                             entry_fee_usd=2), NOW)
    assert r["actionable"]
