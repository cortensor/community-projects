"""Deterministic tests for changewatch.report (delta + echo guard)."""

from __future__ import annotations

import json

from changewatch.models import (
    ChangeFacts,
    CommitInfo,
    FileChange,
    FileClusterReview,
)
from changewatch.report import (
    deterministic_delta,
    headline_is_echo,
    select_previous_profile,
)

PREV_PROFILE = json.dumps(
    {
        "repo_name": "fixture-shop",
        "range": "v1..v2",
        "headline": "New file with pricing rounded per line.",
        "overall_risk": "low",
        "clusters": [
            {
                "cluster": "docs",
                "risk_level": "low",
                "summary": "New file created for pricing rounding per line.",
            },
            {
                "cluster": "src",
                "risk_level": "low",
                "summary": "No significant changes in public APIs or data "
                "formats. The code is updated to round each line to "
                "whole units.",
            },
        ],
    }
)

REVIEWS = [
    FileClusterReview(
        cluster="src",
        summary="The diff only contains minor changes.",
        risk_level="low",
    ),
    FileClusterReview(
        cluster="tests",
        summary="New test file added for `total` function",
        risk_level="low",
    ),
]

FACTS = ChangeFacts(
    repo="/tmp/fixture-shop",
    repo_name="fixture-shop",
    range="v2..v3",
    base="v2",
    head="v3",
    commits=[
        CommitInfo(
            sha="a88f23744814",
            author="Fixture",
            subject="keep cents in pricing; add pricing test",
        )
    ],
    files=[
        FileChange(path="src/pricing.py", status="M", additions=2, deletions=2),
        FileChange(path="tests/test_pricing.py", status="A", additions=5, deletions=0),
    ],
)


def test_deterministic_delta_names_the_change():
    delta = deterministic_delta(PREV_PROFILE, REVIEWS, FACTS)
    assert "v1..v2" in delta
    assert "keep cents in pricing" in delta
    assert "+7/-2" in delta
    assert "tests is a new cluster (low)" in delta
    assert "docs no longer changed" in delta
    assert "src risk unchanged (low)" in delta
    # It must never claim nothing changed when files did change.
    assert "No changes" not in delta


def test_deterministic_delta_no_previous_profile():
    assert deterministic_delta("", REVIEWS, FACTS) == ""


def test_deterministic_delta_bad_previous_profile():
    assert deterministic_delta("not json {", REVIEWS, FACTS) == ""


def test_headline_is_echo_matches_previous_summary():
    headline = (
        "No significant changes in public APIs or data formats. The code "
        "is updated to round each line to whole units."
    )
    assert headline_is_echo(headline, PREV_PROFILE) is True


def test_headline_is_echo_matches_previous_headline():
    assert headline_is_echo(
        "New file with pricing rounded per line.", PREV_PROFILE
    ) is True


def test_headline_is_echo_rejects_new_headline():
    assert headline_is_echo(
        "Pricing now keeps cents; new test covers it.", PREV_PROFILE
    ) is False


def test_headline_is_echo_no_previous_profile():
    assert headline_is_echo("Anything.", "") is False


def test_select_previous_profile_skips_same_range():
    # Re-running v2..v3 must not take the v2..v3 profile as "previous".
    candidates = [
        ("v2..v3", 300.0, "v2-profile"),
        ("v1..v2", 100.0, "v1-profile"),
    ]
    assert select_previous_profile(candidates, "v2..v3") == "v1-profile"


def test_select_previous_profile_picks_newest_other_range():
    candidates = [
        ("v1..v2", 100.0, "v1-profile"),
        ("v0..v1", 200.0, "v0-profile"),
        ("v2..v3", 300.0, "v2-profile"),
    ]
    assert select_previous_profile(candidates, "v2..v3") == "v0-profile"


def test_select_previous_profile_none():
    assert select_previous_profile([], "v2..v3") == ""
    assert select_previous_profile([("v2..v3", 1.0, "x")], "v2..v3") == ""
