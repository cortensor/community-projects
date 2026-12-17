from __future__ import annotations

import pytest

from reprominion.models import Criterion, RunResult, Verdict
from reprominion.verdict import check_criterion, evaluate


def _run(exit_code=0, stdout="", stderr="", timed_out=False):
    return RunResult(
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        duration_s=0.1,
        script_sha256="a" * 64,
    )


EXIT_NONZERO = [Criterion(kind="exit_nonzero")]


def test_failing_assertion_is_reproduced():
    result = evaluate(EXIT_NONZERO, _run(exit_code=1, stderr="AssertionError: bug"))
    assert result.verdict == Verdict.REPRODUCED
    assert result.criterion_results[0].passed is True


def test_passing_script_is_not_reproduced():
    result = evaluate(EXIT_NONZERO, _run(exit_code=0, stdout="OK: bug not reproduced"))
    assert result.verdict == Verdict.NOT_REPRODUCED
    assert result.criterion_results[0].passed is False


def test_combined_contains_criterion():
    criteria = [Criterion(kind="combined_contains", value="BUG REPRODUCED")]
    assert evaluate(criteria, _run(1, stdout="BUG REPRODUCED\n")).verdict == Verdict.REPRODUCED
    assert evaluate(criteria, _run(1, stdout="something else")).verdict == Verdict.NOT_REPRODUCED


def test_all_criteria_must_pass():
    criteria = [Criterion(kind="exit_nonzero"), Criterion(kind="stdout_contains", value="MAGIC")]
    evaluation = evaluate(criteria, _run(1, stdout="no marker"))
    assert evaluation.verdict == Verdict.NOT_REPRODUCED
    assert [r.passed for r in evaluation.criterion_results] == [True, False]


def test_timeout_is_inconclusive():
    evaluation = evaluate(EXIT_NONZERO, _run(None, timed_out=True), timeout_s=5)
    assert evaluation.verdict == Verdict.INCONCLUSIVE
    assert "timed out" in evaluation.reason


def test_guard_violation_is_inconclusive():
    evaluation = evaluate(EXIT_NONZERO, _run(1), guard_violations=["network module import"])
    assert evaluation.verdict == Verdict.INCONCLUSIVE
    assert "static sandbox guard" in evaluation.reason


def test_install_failure_is_inconclusive():
    evaluation = evaluate(EXIT_NONZERO, _run(1), install_ok=False, install_error="pip failed")
    assert evaluation.verdict == Verdict.INCONCLUSIVE
    assert "pip failed" in evaluation.reason


@pytest.mark.parametrize(
    "stderr",
    [
        "SyntaxError: invalid syntax",
        "NameError: name 'foo' is not defined",
        "ModuleNotFoundError: No module named 'openminion'",
        "ImportError: cannot import name 'x'",
    ],
)
def test_script_defects_are_inconclusive(stderr):
    evaluation = evaluate(EXIT_NONZERO, _run(1, stderr=f"Traceback...\n{stderr}"))
    assert evaluation.verdict == Verdict.INCONCLUSIVE
    assert "script defect" in evaluation.reason


def test_assertion_error_is_not_a_script_defect():
    evaluation = evaluate(EXIT_NONZERO, _run(1, stderr="Traceback...\nAssertionError: nope"))
    assert evaluation.verdict == Verdict.REPRODUCED


@pytest.mark.parametrize(
    "criterion, run, expected",
    [
        (Criterion(kind="exit_zero"), _run(0), True),
        (Criterion(kind="stderr_contains", value="boom"), _run(1, stderr="x boom y"), True),
        (Criterion(kind="stdout_not_contains", value="OK"), _run(1, stdout="bad"), True),
        (Criterion(kind="stderr_not_contains", value="OK"), _run(1, stderr="OK"), False),
        (Criterion(kind="combined_not_contains", value="OK"), _run(1, stdout="fine"), True),
    ],
)
def test_check_criterion_matrix(criterion, run, expected):
    assert check_criterion(criterion, run).passed is expected


def test_exit_zero_does_not_match_when_timed_out():
    assert check_criterion(Criterion(kind="exit_zero"), _run(0, timed_out=True)).passed is False
