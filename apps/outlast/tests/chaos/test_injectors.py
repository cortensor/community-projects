"""The provider that fails on purpose, and the seeded schedule of faults and jobs."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from outlast.chaos.faults import FAULT_KINDS, FaultRates, Schedule, build_schedule
from outlast.chaos.flaky_provider import FlakyProvider, load_replay
from outlast.clock import Clock

STATS = Path(__file__).resolve().parents[2] / "research" / "portal-stats-7d-2026-12-17.json"
FAST = Clock(1_000_000)  # latency is drawn on the clock; at this speed it costs no real time


def share(provider: FlakyProvider, requests: int, hours: int = 1) -> float:
    return sum(provider.decide(n, hour=n % hours)[0] for n in range(requests)) / requests


def test_fixed_rate_fails_at_the_rate_and_is_identical_for_one_seed():
    one = FlakyProvider(seed=1, clock=FAST, fail_rate=0.5)
    assert abs(share(one, 2000) - 0.5) <= 0.05
    again = FlakyProvider(seed=1, clock=FAST, fail_rate=0.5)
    other = FlakyProvider(seed=2, clock=FAST, fail_rate=0.5)
    decisions = [one.decide(n, 0) for n in range(200)]
    assert decisions == [again.decide(n, 0) for n in range(200)]
    assert decisions != [other.decide(n, 0) for n in range(200)]


def test_replay_follows_each_hour_of_the_stats_file():
    buckets = load_replay(STATS)
    assert len(buckets) == 137  # hours that had traffic; empty hours say nothing and are left out
    hourly_mean = sum(b.fail_rate for b in buckets) / len(buckets)
    provider = FlakyProvider(seed=3, clock=FAST, replay_path=STATS)
    assert abs(share(provider, 13_700, hours=137) - hourly_mean) <= 0.05
    worst = max(range(137), key=lambda h: buckets[h].fail_rate)
    best = min(range(137), key=lambda h: buckets[h].fail_rate)
    in_worst = sum(provider.decide(n, worst)[0] for n in range(400)) / 400
    in_best = sum(provider.decide(n, best)[0] for n in range(400)) / 400
    assert abs(in_worst - buckets[worst].fail_rate) <= 0.08 and abs(in_best - buckets[best].fail_rate) <= 0.08
    assert provider.decide(5, 137) == provider.decide(5, 0)  # the week repeats


def test_replay_latency_matches_the_hours_percentiles_and_is_capped():
    provider = FlakyProvider(seed=4, clock=FAST, replay_path=STATS, latency_cap=600.0)
    bucket = load_replay(STATS)[10]
    drawn = sorted(provider.decide(n, 10)[1] for n in range(4000))
    assert drawn[-1] <= 600.0 and drawn[0] > 0
    assert 0.7 * bucket.p50 <= drawn[2000] <= 1.3 * bucket.p50


def test_over_http_a_failure_is_a_502_and_a_success_is_a_chat_completion():
    body = {"model": "sim", "messages": [{"role": "user", "content": "hi"}]}
    with FlakyProvider(seed=1, clock=FAST, fail_rate=1.0) as down:
        assert httpx.post(f"{down.url}/chat/completions", json=body, timeout=5).status_code == 502
        assert (down.requests, down.failures) == (1, 1)
    with FlakyProvider(seed=1, clock=FAST, fail_rate=0.0) as up:
        reply = httpx.post(f"{up.url}/chat/completions", json=body, timeout=5)
        assert reply.status_code == 200 and reply.json()["choices"][0]["message"]["content"]
        assert (up.requests, up.failures) == (1, 0)


def test_provider_needs_exactly_one_mode():
    with pytest.raises(ValueError):
        FlakyProvider(seed=1, clock=FAST)
    with pytest.raises(ValueError):
        FlakyProvider(seed=1, clock=FAST, fail_rate=0.5, replay_path=STATS)


def test_schedule_is_the_same_for_one_seed_and_differs_between_seeds():
    one = build_schedule(7, jobs=200, duration=86_400.0)
    assert one == build_schedule(7, jobs=200, duration=86_400.0)
    assert one.digest() == build_schedule(7, jobs=200, duration=86_400.0).digest()
    assert one.digest() != build_schedule(8, jobs=200, duration=86_400.0).digest()
    assert Schedule.from_json(json.loads(json.dumps(one.to_json()))) == one


def test_schedule_has_every_fault_kind_inside_the_fault_phase():
    schedule = build_schedule(7, jobs=200, duration=86_400.0)
    assert {fault.kind for fault in schedule.events} == set(FAULT_KINDS)
    assert all(0 <= fault.at and fault.at + fault.duration <= 86_400.0 for fault in schedule.events)
    assert [f.at for f in schedule.events] == sorted(f.at for f in schedule.events)
    assert {f.mode for f in schedule.events if f.kind == "partition"} <= {"drop", "stall", "mute"}


def test_schedule_jobs_duplicates_and_conflicts():
    rates = FaultRates(duplicate_share=0.05, conflicting_share=0.05)
    schedule = build_schedule(7, jobs=200, duration=86_400.0, rates=rates)
    normal = {j.business_key: j for j in schedule.jobs if j.kind == "normal"}
    duplicates = [j for j in schedule.jobs if j.kind == "duplicate"]
    conflicting = [j for j in schedule.jobs if j.kind == "conflicting"]
    assert (len(normal), len(duplicates), len(conflicting)) == (200, 10, 10)
    assert all(j.submitter == "a" for j in normal.values())
    for extra in duplicates + conflicting:
        first = normal[extra.business_key]
        assert extra.at > first.at
        assert (extra.input == first.input) == (extra.kind == "duplicate")
    assert {j.submitter for j in duplicates} == {"a2"} and {j.submitter for j in conflicting} == {"b"}
    assert len({j.business_key for j in duplicates + conflicting}) == 20  # one extra per key at most
    assert all(0 <= j.at <= 86_400.0 for j in schedule.jobs)
    assert [j.at for j in schedule.jobs] == sorted(j.at for j in schedule.jobs)


def test_a_duplicate_comes_from_the_same_sender_and_a_conflict_from_another():
    """"a2" is a second outbox of sender a that has no record of what a sent. A key reused by
    a different sender is not a duplicate."""
    from outlast.chaos.common import SUBMITTERS, sender_name

    assert sender_name("a") == sender_name("a2") == "chaos.field.a"
    assert sender_name("b") == "chaos.field.b"
    assert tuple(SUBMITTERS) == ("a", "a2", "b")
