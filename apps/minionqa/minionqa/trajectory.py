"""Trajectory recording types and assertion checking.

The checker is a pure function over (case, recorded trajectory, answer)
so it can be unit-tested with fixtures and reused for recorded replays.
Every check produces a human-readable detail line: what was expected,
what actually happened, and where they diverged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .cases import Case, ExpectedCall


@dataclass
class ToolCall:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    result: Any = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "args": self.args,
            "result": self.result,
            "error": self.error,
        }


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class CaseVerdict:
    case_id: str
    passed: bool
    checks: list[Check]

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]


def _match_value(expected: Any, actual: Any) -> tuple[bool, str]:
    """Match one expected argument value (exact or matcher mapping)."""
    if isinstance(expected, dict) and len(expected) >= 1 and all(
        k in {"any", "contains", "regex", "approx", "tol"} for k in expected
    ):
        if expected.get("any"):
            return True, "any"
        if "contains" in expected:
            ok = str(expected["contains"]) in str(actual)
            return ok, f"contains {expected['contains']!r}"
        if "regex" in expected:
            ok = re.search(str(expected["regex"]), str(actual)) is not None
            return ok, f"matches /{expected['regex']}/"
        if "approx" in expected:
            tol = float(expected.get("tol", 1e-6))
            try:
                ok = abs(float(actual) - float(expected["approx"])) <= tol
            except (TypeError, ValueError):
                ok = False
            return ok, f"approx {expected['approx']} ±{tol}"
    # Numeric equality across int/float/str representations the model emits.
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        try:
            if float(actual) == float(expected):
                return True, f"== {expected!r}"
        except (TypeError, ValueError):
            pass
    ok = actual == expected
    return ok, f"== {expected!r}"


def _call_matches(expected: ExpectedCall, actual: ToolCall) -> tuple[bool, list[str]]:
    """Return (matched, per-arg detail lines) for one expected/actual pair."""
    if expected.tool != actual.tool:
        return False, [f"tool: expected {expected.tool!r}, got {actual.tool!r}"]
    lines = []
    ok = True
    for key, exp_val in expected.args.items():
        if key not in actual.args:
            ok = False
            lines.append(f"arg {key!r}: missing (expected {exp_val!r})")
            continue
        matched, how = _match_value(exp_val, actual.args[key])
        if not matched:
            ok = False
            lines.append(
                f"arg {key!r}: expected {how}, got {actual.args[key]!r}"
            )
    return ok, lines


def _fmt_call(call: ToolCall) -> str:
    args = ", ".join(f"{k}={v!r}" for k, v in call.args.items())
    return f"{call.tool}({args})"


def check_case(case: Case, trajectory: list[ToolCall], answer: str) -> CaseVerdict:
    exp = case.expect
    checks: list[Check] = []
    actual_desc = (
        " -> ".join(_fmt_call(c) for c in trajectory) if trajectory else "(no tool calls)"
    )

    # --- expected tool calls: ordered subsequence (or exact sequence) ---
    if exp.exact_order:
        names_ok = [c.tool for c in trajectory] == [e.tool for e in exp.tool_calls]
        checks.append(
            Check(
                "trajectory.exact_order",
                names_ok,
                f"expected sequence {[e.tool for e in exp.tool_calls]}, "
                f"actual {actual_desc}",
            )
        )
        pairs = list(zip(exp.tool_calls, trajectory))
    else:
        pairs = []
        cursor = 0
        for expected in exp.tool_calls:
            found_at = None
            arg_problems: list[str] = []
            for idx in range(cursor, len(trajectory)):
                if trajectory[idx].tool != expected.tool:
                    continue
                matched, problems = _call_matches(expected, trajectory[idx])
                if matched:
                    found_at = idx
                    break
                arg_problems = problems  # remember closest same-tool mismatch
            if found_at is None:
                if arg_problems:
                    detail = (
                        f"tool {expected.tool!r} was called but arguments "
                        f"diverged: {'; '.join(arg_problems)} | actual: {actual_desc}"
                    )
                else:
                    detail = (
                        f"expected tool call {expected.tool!r} never happened "
                        f"| actual: {actual_desc}"
                    )
                checks.append(Check(f"tool_call:{expected.tool}", False, detail))
            else:
                pairs.append((expected, trajectory[found_at]))
                cursor = found_at + 1
                checks.append(
                    Check(
                        f"tool_call:{expected.tool}",
                        True,
                        f"matched {_fmt_call(trajectory[found_at])}",
                    )
                )
    if exp.exact_order:
        for expected, actual in pairs:
            matched, problems = _call_matches(expected, actual)
            checks.append(
                Check(
                    f"tool_call:{expected.tool}",
                    matched,
                    f"matched {_fmt_call(actual)}"
                    if matched
                    else "; ".join(problems) + f" | actual: {actual_desc}",
                )
            )

    # --- call-count bounds ---
    n = len(trajectory)
    if exp.min_tool_calls is not None:
        checks.append(
            Check(
                "tool_calls.min",
                n >= exp.min_tool_calls,
                f"expected at least {exp.min_tool_calls} tool call(s), got {n}",
            )
        )
    if exp.max_tool_calls is not None:
        checks.append(
            Check(
                "tool_calls.max",
                n <= exp.max_tool_calls,
                f"expected at most {exp.max_tool_calls} tool call(s), got {n}"
                + (f" | actual: {actual_desc}" if n > exp.max_tool_calls else ""),
            )
        )

    # --- final answer assertions ---
    answer_norm = answer or ""
    for needle in exp.answer_contains:
        # Tolerate thousands separators the model may add: 122,206 vs 122206.
        found = needle in answer_norm or needle in answer_norm.replace(",", "")
        checks.append(
            Check(
                f"answer.contains:{needle}",
                found,
                f"answer contains {needle!r}"
                if found
                else f"answer does not contain {needle!r}: {answer_norm[:200]!r}",
            )
        )
    for needle in exp.answer_not_contains:
        found = needle in answer_norm
        checks.append(
            Check(
                f"answer.not_contains:{needle}",
                not found,
                f"answer unexpectedly contains {needle!r}"
                if found
                else f"answer free of {needle!r}",
            )
        )

    return CaseVerdict(
        case_id=case.id,
        passed=all(c.passed for c in checks),
        checks=checks,
    )
