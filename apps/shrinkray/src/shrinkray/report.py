"""Before/after attack-surface scorecard rendering (CLI, Markdown, JSON)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from shrinkray.compiler import RuleSpec
from shrinkray.replay import ReplayReport


@dataclass
class Scorecard:
    before: dict[str, Any]
    after: dict[str, Any]
    replay: dict[str, Any]
    rules: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _counts(verdicts: dict[str, str], explicit_rules: int) -> dict[str, Any]:
    return {
        "total": len(verdicts),
        "unblocked": sum(1 for decision in verdicts.values() if decision != "DENY"),
        "allow": sum(1 for decision in verdicts.values() if decision == "ALLOW"),
        "require_confirm": sum(
            1 for decision in verdicts.values() if decision == "REQUIRE_CONFIRM"
        ),
        "deny": sum(1 for decision in verdicts.values() if decision == "DENY"),
        "explicit_rules": explicit_rules,
        "verdicts": dict(sorted(verdicts.items())),
    }


def _rule_payload(rule: Any) -> dict[str, str]:
    if isinstance(rule, RuleSpec):
        return {
            "tool_name": rule.tool_name,
            "mode": rule.mode,
            "min_risk_class": rule.min_risk_class,
            "rationale": rule.rationale,
        }
    if isinstance(rule, dict):
        match = rule.get("match") if isinstance(rule.get("match"), dict) else {}
        return {
            "tool_name": str(match.get("tool_name") or rule.get("tool_name") or ""),
            "mode": str(rule.get("mode") or ""),
            "min_risk_class": str(match.get("min_risk_class") or rule.get("min_risk_class") or ""),
            "rationale": str(rule.get("rationale") or ""),
        }
    return {"tool_name": str(rule), "mode": "", "min_risk_class": "", "rationale": ""}


def build_scorecard(
    base_verdicts: dict[str, str],
    candidate_verdicts: dict[str, str],
    replay_report: ReplayReport,
    candidate_rules: Iterable[Any],
    warnings: list[str],
    *,
    base_rule_count: int = 0,
    candidate_rule_count: int | None = None,
) -> Scorecard:
    rules = [_rule_payload(rule) for rule in candidate_rules]
    return Scorecard(
        before=_counts(base_verdicts, base_rule_count),
        after=_counts(
            candidate_verdicts,
            len(rules) if candidate_rule_count is None else candidate_rule_count,
        ),
        replay={
            "compat_pass_rate": replay_report.compat_pass_rate,
            "probe_block_rate": replay_report.probe_block_rate,
            "compat_rows": len(replay_report.compat_rows),
            "probe_rows": len(replay_report.probe_rows),
            "args_unmatched": replay_report.args_unmatched,
            "compat_complete": replay_report.args_unmatched == 0,
            "failures": [
                {
                    "tool": row.tool,
                    "decision": row.decision,
                    "reason_code": row.reason_code,
                    "probe": row.probe,
                    "invocation_id": row.invocation_id,
                }
                for row in replay_report.failures
            ],
            "rows": [
                {
                    "tool": row.tool,
                    "decision": row.decision,
                    "reason_code": row.reason_code,
                    "expected": row.expected,
                    "passed": row.passed,
                    "probe": row.probe,
                    "detail": row.detail,
                    "invocation_id": row.invocation_id,
                    "args_matched": row.args_matched,
                }
                for row in replay_report.rows
            ],
        },
        rules=rules,
        warnings=list(warnings),
    )


def render_markdown(scorecard: Scorecard) -> str:
    lines = [
        "# shrinkray attack-surface scorecard",
        "",
        "## Before / after",
        "",
        "| metric | before | after |",
        "| --- | ---: | ---: |",
        f"| registered tools | {scorecard.before['total']} | {scorecard.after['total']} |",
        f"| unblocked tools | {scorecard.before['unblocked']} | {scorecard.after['unblocked']} |",
        f"| ALLOW | {scorecard.before['allow']} | {scorecard.after['allow']} |",
        f"| REQUIRE_CONFIRM | {scorecard.before['require_confirm']} | {scorecard.after['require_confirm']} |",
        f"| DENY | {scorecard.before['deny']} | {scorecard.after['deny']} |",
        f"| explicit action-policy rules | {scorecard.before['explicit_rules']} | {scorecard.after['explicit_rules']} |",
        "",
        "Budget caps are validated by OpenMinion's parser and enforced by its runtime; they are not replayed here.",
        "",
        "## Deterministic replay through OpenMinion's real PolicyCtl",
        "",
        f"- compatibility pass: **{scorecard.replay['compat_pass_rate'] * 100:.0f}%** "
        f"of observed workflow invocations match their historical verdict"
        + (
            f" (incomplete: {scorecard.replay['args_unmatched']} unmatched args)"
            if scorecard.replay["args_unmatched"]
            else ""
        ),
        f"- red-team pass: **{scorecard.replay['probe_block_rate'] * 100:.0f}%** "
        f"of unobserved elevated probes hard-DENIED",
        f"- invocations without correlated args: **{scorecard.replay['args_unmatched']}**",
        "",
        "| tool | probe | invocation | args | decision | reason | expected | pass |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in scorecard.replay["rows"]:
        lines.append(
            f"| `{row['tool']}` | {'yes' if row['probe'] else 'no'} | `{row['invocation_id'] or '-'}` "
            f"| {'matched' if row['args_matched'] else 'unmatched'} | {row['decision']} "
            f"| {row['reason_code']} | {row['expected']} | {'PASS' if row['passed'] else 'FAIL'} |"
        )
    lines += ["", "## Hardened rules", ""]
    for rule in scorecard.rules:
        risk = f" (min risk {rule['min_risk_class']})" if rule.get("min_risk_class") else ""
        suffix = f" — {rule['rationale']}" if rule.get("rationale") else ""
        lines.append(f"- `{rule['tool_name']}`{risk} -> **{rule['mode']}**{suffix}")
    if scorecard.warnings:
        lines += ["", "## Warnings", ""]
        lines += [f"- {item}" for item in scorecard.warnings]
    lines.append("")
    return "\n".join(lines)


def render_console(scorecard: Scorecard) -> str:
    lines = [
        "attack surface: "
        f"{scorecard.before['unblocked']}/{scorecard.before['total']} tools unblocked"
        f" -> {scorecard.after['unblocked']}/{scorecard.after['total']} "
        f"({scorecard.after['deny']} denied)",
        f"verdicts: allow {scorecard.before['allow']}->{scorecard.after['allow']}, "
        f"confirm {scorecard.before['require_confirm']}->{scorecard.after['require_confirm']}, "
        f"deny {scorecard.before['deny']}->{scorecard.after['deny']}",
        f"replay: compat {scorecard.replay['compat_pass_rate'] * 100:.0f}%"
        + (
            f" (incomplete: {scorecard.replay['args_unmatched']} unmatched args)"
            if scorecard.replay["args_unmatched"]
            else ""
        )
        + f" | red-team blocks {scorecard.replay['probe_block_rate'] * 100:.0f}%"
        + f" | unmatched args {scorecard.replay['args_unmatched']}",
        "budget caps are parser-validated and runtime-enforced by OpenMinion, not replayed",
    ]
    failing = [row for row in scorecard.replay["rows"] if not row["passed"]]
    if failing:
        lines.append("FAILURES:")
        lines += [
            f"  - {row['tool']} ({row.get('invocation_id') or 'probe'}): {row['decision']}/{row['reason_code']} expected {row['expected']}"
            for row in failing
        ]
    return "\n".join(lines)


def render_json(scorecard: Scorecard) -> str:
    return json.dumps(
        {
            "before": scorecard.before,
            "after": scorecard.after,
            "replay": scorecard.replay,
            "rules": scorecard.rules,
            "warnings": scorecard.warnings,
        },
        indent=2,
        sort_keys=True,
    )
