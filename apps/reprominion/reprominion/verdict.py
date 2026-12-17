"""Deterministic verdicts: criteria vs. an actual sandbox run."""

from __future__ import annotations

import re

from .models import (
    Criterion,
    CriterionResult,
    RunResult,
    Verdict,
    VerdictEvaluation,
)

# A model-authored script that fails to even start is a script defect, not a
# reproduced bug. These exception names in stderr make a nonzero exit
# INCONCLUSIVE so the retry loop can ask the planner to fix its script.
_SCRIPT_DEFECT_RE = re.compile(
    r"\b(?:SyntaxError|IndentationError|TabError|NameError|ModuleNotFoundError|ImportError)\b"
)
_TAIL_CHARS = 1500


def check_criterion(criterion: Criterion, run: RunResult) -> CriterionResult:
    """Evaluate one criterion against a completed run."""

    kind = criterion.kind
    value = criterion.value or ""
    combined = f"{run.stdout}\n{run.stderr}"
    passed = False
    detail = ""
    if kind == "exit_nonzero":
        passed = run.exit_code is not None and run.exit_code != 0 and not run.timed_out
        detail = f"exit_code={run.exit_code}"
    elif kind == "exit_zero":
        passed = run.exit_code == 0 and not run.timed_out
        detail = f"exit_code={run.exit_code}"
    elif kind == "stdout_contains":
        passed = value in run.stdout
        detail = f"stdout contains {value!r}: {passed}"
    elif kind == "stderr_contains":
        passed = value in run.stderr
        detail = f"stderr contains {value!r}: {passed}"
    elif kind == "combined_contains":
        passed = value in combined
        detail = f"stdout+stderr contains {value!r}: {passed}"
    elif kind == "stdout_not_contains":
        passed = value not in run.stdout
        detail = f"stdout does not contain {value!r}: {passed}"
    elif kind == "stderr_not_contains":
        passed = value not in run.stderr
        detail = f"stderr does not contain {value!r}: {passed}"
    elif kind == "combined_not_contains":
        passed = value not in combined
        detail = f"stdout+stderr does not contain {value!r}: {passed}"
    else:  # pragma: no cover - Literal keeps this unreachable
        detail = f"unknown criterion {kind!r}"
    return CriterionResult(kind=kind, value=criterion.value, passed=passed, detail=detail)


def evaluate(
    criteria: list[Criterion],
    run: RunResult,
    *,
    install_ok: bool = True,
    install_error: str | None = None,
    guard_violations: list[str] | None = None,
    timeout_s: float | None = None,
) -> VerdictEvaluation:
    """Deterministically map one run to REPRODUCED / NOT_REPRODUCED / INCONCLUSIVE."""

    if guard_violations:
        return VerdictEvaluation(
            verdict=Verdict.INCONCLUSIVE,
            reason="script rejected by the static sandbox guard: "
            + "; ".join(guard_violations),
        )
    if not install_ok:
        return VerdictEvaluation(
            verdict=Verdict.INCONCLUSIVE,
            reason=f"sandbox environment failed: {install_error or 'unknown install error'}",
        )
    if run.timed_out:
        limit = timeout_s if timeout_s is not None else run.timed_out_after_s
        return VerdictEvaluation(
            verdict=Verdict.INCONCLUSIVE,
            reason=f"repro script timed out after {limit:.0f}s" if limit else "repro script timed out",
        )
    if run.exit_code is None and not run.stderr:
        return VerdictEvaluation(
            verdict=Verdict.INCONCLUSIVE,
            reason="repro script produced no exit code (sandbox launch failure)",
        )
    if run.exit_code not in (0, None):
        stderr_tail = run.stderr[-_TAIL_CHARS:]
        defect = _SCRIPT_DEFECT_RE.search(stderr_tail)
        if defect:
            return VerdictEvaluation(
                verdict=Verdict.INCONCLUSIVE,
                reason=(
                    f"script failed with {defect.group(0)} before exercising the bug "
                    "(likely a script defect, not a reproduction)"
                ),
            )
    results = [check_criterion(criterion, run) for criterion in criteria]
    if results and all(result.passed for result in results):
        return VerdictEvaluation(
            verdict=Verdict.REPRODUCED,
            reason="all criteria matched: "
            + "; ".join(result.detail for result in results),
            criterion_results=results,
        )
    failed = [result.detail for result in results if not result.passed]
    return VerdictEvaluation(
        verdict=Verdict.NOT_REPRODUCED,
        reason="criteria did not match: " + "; ".join(failed or ["no criteria supplied"]),
        criterion_results=results,
    )
