"""Guard rails for the probe suite itself.

A probe that classifies a failure by "an exception was raised" turns a fixed bug into
a false positive the day upstream changes the error path, which is exactly what
happened to P02/P03 on openminion 0.1.25. These tests pin the classification.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "probes"))

import run_probes  # noqa: E402


def test_channel_failure_matches_the_gate_errors() -> None:
    assert run_probes._channel_failure(
        "RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)"
    )
    assert run_probes._channel_failure(
        "ValueError: Session 'poisoned' belongs to channel '', not 'console'"
    )


def test_channel_failure_does_not_match_a_provider_error() -> None:
    # On 0.1.25 the channel gate lets the turn through and the unreachable mock
    # provider raises instead; that must not be reported as the channel bug.
    assert not run_probes._channel_failure(
        "ProviderError: PROVIDER_ERROR: the configured model provider failed "
        "(openai request failed: [Errno 111] Connection refused)"
    )


def test_probe_suite_has_ten_probes() -> None:
    assert len(run_probes.PROBES) == 10
    ids = [probe.__name__ for probe in run_probes.PROBES]
    assert len(set(ids)) == 10
