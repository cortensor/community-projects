from __future__ import annotations

import pytest
from pydantic import ValidationError

from reprominion.models import Criterion, ReproPlan, VerdictReport, Verdict


def test_plan_defaults_criteria():
    plan = ReproPlan(
        bug_summary="x",
        script="assert 1 == 2",
        expectation="1 == 1",
    )
    assert plan.package == "openminion"
    assert plan.version == "0.1.27"
    assert [c.kind for c in plan.criteria] == ["exit_nonzero"]


def test_plan_empty_criteria_falls_back_to_exit_nonzero():
    plan = ReproPlan(
        bug_summary="x",
        script="assert 1 == 2",
        expectation="1 == 1",
        criteria=[],
    )
    assert plan.criteria == [Criterion(kind="exit_nonzero")]


def test_plan_rejects_empty_script():
    with pytest.raises(ValidationError):
        ReproPlan(bug_summary="x", script="   ", expectation="y")


def test_criterion_requires_value_for_contains():
    with pytest.raises(ValidationError):
        Criterion(kind="stdout_contains")
    criterion = Criterion(kind="stdout_contains", value="BUG")
    assert criterion.value == "BUG"


def test_plan_tolerates_alternate_model_key_shapes():
    plan = ReproPlan.model_validate(
        {
            "verdict": "REPRODUCED",
            "rationale": "bare respond args are not detected",
            "script": "assert 1 == 2",
            "task_update": {"action": "start"},
        }
    )
    assert plan.bug_summary == "bare respond args are not detected"
    assert plan.script == "assert 1 == 2"
    assert plan.expectation
    assert plan.criteria == [Criterion(kind="exit_nonzero")]


def test_plan_unwraps_nested_plan_object():
    plan = ReproPlan.model_validate(
        {
            "plan": {
                "bug_summary": "wrapped",
                "script": "assert 1 == 2",
                "expectation": "expected",
            }
        }
    )
    assert plan.bug_summary == "wrapped"
    assert plan.script == "assert 1 == 2"


def test_plan_tolerates_alternative_self_designed_schema():
    plan = ReproPlan.model_validate(
        {
            "schema_version": "1.0",
            "issue": "openminion/openminion#1219",
            "package": {"name": "openminion", "version": "0.1.27"},
            "objective": "verify bare respond args are detected",
            "strategy": "call the public helpers",
            "script": "assert 1 == 2",
            "expected_assertion": "the final assertion fails",
            "controls": ["wrapped payload still extracts"],
        }
    )
    assert plan.package == "openminion"
    assert plan.version == "0.1.27"
    assert plan.bug_summary == "verify bare respond args are detected"
    assert plan.expectation == "the final assertion fails"
    assert plan.criteria == [Criterion(kind="exit_nonzero")]


def test_plan_still_requires_script_in_alternate_shape():
    with pytest.raises(ValidationError):
        ReproPlan.model_validate({"verdict": "REPRODUCED", "rationale": "no script here"})


def test_verdict_values():
    assert [v.value for v in Verdict] == ["REPRODUCED", "NOT_REPRODUCED", "INCONCLUSIVE"]


def test_report_roundtrip():
    report = VerdictReport(
        issue="openminion/openminion#1",
        repo="openminion/openminion",
        issue_number=1,
        verdict=Verdict.NOT_REPRODUCED,
        reason="criteria did not match",
        attempts=1,
        max_attempts=2,
        package="openminion",
        version="0.1.27",
    )
    data = report.model_dump(mode="json")
    assert data["verdict"] == "NOT_REPRODUCED"
    again = VerdictReport.model_validate(data)
    assert again.verdict == Verdict.NOT_REPRODUCED
