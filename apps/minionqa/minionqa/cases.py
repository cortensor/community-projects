"""YAML test-case loading and validation for MinionQA.

A case file describes a suite: shared agent instructions plus a list of
cases. Each case is a prompt plus expectations over the tool-call
trajectory and the final answer:

    suite: example
    instructions: "You are a careful assistant..."
    cases:
      - id: big-add
        prompt: "Use the add tool to compute 48291 + 73915..."
        expect:
          tool_calls:            # ordered subsequence by default
            - tool: add
              args: {a: 48291, b: 73915}
          answer_contains: ["122206"]
          answer_not_contains: ["error"]
          min_tool_calls: 1
          max_tool_calls: 3
          exact_order: false     # true = trajectory must match exactly

Argument expectations are subset matches. A value may also be a matcher
mapping: {any: true}, {contains: "sub"}, {regex: "^a.*$"},
{approx: 1104.15, tol: 0.01}.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class CaseFileError(ValueError):
    pass


@dataclass
class ExpectedCall:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Expectation:
    tool_calls: list[ExpectedCall] = field(default_factory=list)
    answer_contains: list[str] = field(default_factory=list)
    answer_not_contains: list[str] = field(default_factory=list)
    min_tool_calls: int | None = None
    max_tool_calls: int | None = None
    exact_order: bool = False


@dataclass
class Case:
    id: str
    prompt: str
    expect: Expectation = field(default_factory=Expectation)
    notes: str = ""


@dataclass
class Suite:
    name: str
    instructions: str
    cases: list[Case]
    source: str = ""


def _parse_expectation(raw: Any, case_id: str) -> Expectation:
    if raw is None:
        return Expectation()
    if not isinstance(raw, dict):
        raise CaseFileError(f"case {case_id!r}: 'expect' must be a mapping")
    calls = []
    for i, item in enumerate(raw.get("tool_calls") or []):
        if not isinstance(item, dict) or "tool" not in item:
            raise CaseFileError(
                f"case {case_id!r}: expect.tool_calls[{i}] needs a 'tool' key"
            )
        args = item.get("args") or {}
        if not isinstance(args, dict):
            raise CaseFileError(
                f"case {case_id!r}: expect.tool_calls[{i}].args must be a mapping"
            )
        calls.append(ExpectedCall(tool=str(item["tool"]), args=dict(args)))
    return Expectation(
        tool_calls=calls,
        answer_contains=[str(s) for s in raw.get("answer_contains") or []],
        answer_not_contains=[str(s) for s in raw.get("answer_not_contains") or []],
        min_tool_calls=raw.get("min_tool_calls"),
        max_tool_calls=raw.get("max_tool_calls"),
        exact_order=bool(raw.get("exact_order", False)),
    )


def load_suite(path: str | Path) -> Suite:
    p = Path(path)
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CaseFileError(f"case file not found: {p}") from None
    except yaml.YAMLError as exc:
        raise CaseFileError(f"invalid YAML in {p}: {exc}") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list):
        raise CaseFileError(f"{p}: top level must be a mapping with a 'cases' list")
    cases: list[Case] = []
    seen: set[str] = set()
    for i, item in enumerate(raw["cases"]):
        if not isinstance(item, dict) or "id" not in item or "prompt" not in item:
            raise CaseFileError(f"{p}: cases[{i}] needs 'id' and 'prompt'")
        case_id = str(item["id"])
        if case_id in seen:
            raise CaseFileError(f"{p}: duplicate case id {case_id!r}")
        seen.add(case_id)
        cases.append(
            Case(
                id=case_id,
                prompt=str(item["prompt"]),
                expect=_parse_expectation(item.get("expect"), case_id),
                notes=str(item.get("notes", "")),
            )
        )
    if not cases:
        raise CaseFileError(f"{p}: no cases defined")
    return Suite(
        name=str(raw.get("suite", p.stem)),
        instructions=str(raw.get("instructions", "You are a helpful assistant.")),
        cases=cases,
        source=str(p),
    )
