"""Each arm, run by the real runner with no faults and a provider that never fails. If the
first test fails the benchmark is broken, not the thing it measures."""

from __future__ import annotations

import pytest

from outlast.chaos.faults import FaultRates, Schedule, build_schedule
from outlast.chaos.flaky_provider import FlakyProvider
from outlast.chaos.runner import ARMS, run_arm
from outlast.clock import Clock

pytestmark = pytest.mark.slow


def calm(seed: int, jobs: int, *, duplicates: float = 0.0, conflicts: float = 0.0) -> Schedule:
    """Ten simulated minutes of arrivals and no faults at all."""
    rates = FaultRates(duplicate_share=duplicates, conflicting_share=conflicts)
    full = build_schedule(seed, jobs=jobs, duration=600.0, rates=rates)
    return Schedule(full.seed, full.duration, (), full.jobs)


def run(arm: str, schedule: Schedule, tmp_path, steps: int = 2) -> dict:
    return run_arm(arm, schedule, tmp_path, speed=60.0, steps=steps, provider="fixed:0.0", settle=3600.0)


def model_seconds(seed: int, requests: int) -> float:
    """What the stand-in provider makes its first `requests` calls last, in all."""
    with FlakyProvider(seed=seed, clock=Clock(60.0), fail_rate=0.0) as provider:
        return sum(provider.decide(n, 0)[1] for n in range(requests))


@pytest.mark.parametrize("arm", list(ARMS))
def test_each_arm_completes_ten_jobs_and_two_duplicates_without_faults(tmp_path, arm):
    result = run(arm, calm(1, 10, duplicates=0.2), tmp_path)
    assert result["phases"]["settled"], result
    assert result["submissions"] == {"normal": 10, "duplicate": 2}
    assert result["counts"]["completed"] == 10, result
    assert result["provider"]["failures"] == 0 and result["provider"]["requests"] == 20  # 2 calls per job, once
    states = result["sender_states"]  # how the senders' own records ended: 10 jobs and 2 duplicates
    assert sum(states.values()) == 12 and {name.upper() for name in states} == {"DONE"}
    took = result["seconds_to_record"]  # simulated seconds from the scheduled submission to the ledger row
    assert len(took) == 10 and took == sorted(took) and took[-1] < 600.0
    # A row is written after its job's two model calls, and the 20 calls' durations are fixed
    # by the seed, so together the ten times cannot be shorter than the calls themselves.
    assert sum(took) >= model_seconds(seed=1, requests=20) - 0.5  # ten times, each rounded to 0.1 s


@pytest.mark.parametrize(("arm", "wrong"), [("baseline1", 2), ("baseline2", 0), ("outlast", 0)])
def test_a_key_reused_by_another_sender_with_other_input(tmp_path, arm, wrong):
    """Two of ten keys are sent a second time, with other input, by a second sender. With the
    business key as the idempotency key, stock A2A replays the first job whatever the sender
    and arguments, so the second sender is told its input was recorded: wrong, with no fault
    involved. baseline2 puts the sender in its keys and checks its own ledger, and Outlast
    answers CONFLICT."""
    result = run(arm, calm(1, 10, conflicts=0.2), tmp_path)
    assert result["phases"]["settled"], result
    assert result["counts"]["wrong"] == wrong, result
    assert result["counts"]["completed"] == 10 - wrong
    assert result["counts"]["duplicated"] == result["counts"]["lost"] == 0


def test_baseline_settings_recorded(tmp_path):
    result = run("baseline1", calm(2, 2), tmp_path, steps=1)
    settings = result["settings"]
    assert settings["inner_attempts_per_model_call"] == 3
    assert "RetryConfig" in settings["inner_attempts_source"]
    assert settings["a2a_job_threads"] == settings["outlast_worker_pool"] == 8
    assert settings["openminion"] == "0.1.27" and settings["baseline1_retries"] == 5
    assert settings["model_call_timeout_clock_seconds"] == 600.0
    assert settings["a2a_request_timeout_real_seconds"] == 0.3
    assert settings["baseline_job_deadline_clock_seconds"] == 7200.0
    assert result["schedule_digest"] == calm(2, 2).digest()
