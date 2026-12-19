"""Grounding verification for Analyzer-agent output.

Small local models sometimes cite tool names that do not exist. The compiler's
output must be grounded in the real trace, so every tool the Analyzer mentions
is checked against the inventory + observed keys; hallucinated names trigger
exactly one repair turn in the same session (``resume=True``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


KNOWN_NON_TOOL_TERMS = frozenset(
    {
        "action_policy",
        "tool_policy",
        "default_action",
        "require_confirm",
        "allow_read_only_without_prompt",
        "max_calls_per_run",
        "max_calls_per_tool",
        "min_risk_class",
        "policy_db",
        "risk_class",
        "state_change",
        "read_only",
        "write_safe",
        "power_user",
        "invocation_hash",
        "invocation_id",
        "session_id",
        "reason_code",
        "side_effects",
        "default_confirm",
        "sensitive_targets",
        "args_matched",
        "final_decision",
        "risk_spec",
        "reason_codes",
        "cited_tools",
        "risk_narrative",
        "notable_risks",
        "explicit_allow",
        "config_rule_auto",
        "config_rule_ask",
        "config_rule_block",
        "read_only_allow",
        "unknown_reversibility",
    }
)

_SNAKE_CASE_RE = re.compile(r"(?<![\w.])([a-z][a-z0-9]*(?:_[a-z0-9]+)+(?:\.[a-z][a-z0-9]*(?:_[a-z0-9]+)+)?)(?!\w)")
_BACKTICK_RE = re.compile(r"`([^`]+)`")


@dataclass
class GroundingResult:
    grounded: bool
    missing: list[str] = field(default_factory=list)
    present: list[str] = field(default_factory=list)


def extract_cited_tools(payload: Any, valid_names: set[str]) -> list[str]:
    """Collect real and hallucinated tool-like citations from analyzer output.

    Besides the structured ``cited_tools`` field, scan prose for backticked
    tokens and snake_case identifiers. Policy vocabulary is allowlisted; every
    other tool-looking token is treated as a citation and must exist in
    ``valid_names``.
    """
    cited: list[str] = []

    def add(name: str) -> None:
        name = name.strip().strip("`")
        if name and name not in KNOWN_NON_TOOL_TERMS and name not in cited:
            cited.append(name)

    raw_list = getattr(payload, "cited_tools", None) or []
    for item in raw_list:
        add(str(item))

    narratives = [
        str(getattr(payload, "summary", "") or ""),
        str(getattr(payload, "risk_narrative", "") or ""),
    ]
    notable = getattr(payload, "notable_risks", None) or []
    if isinstance(notable, list):
        narratives.extend(str(item) for item in notable)
    else:
        narratives.append(str(notable))

    for text in narratives:
        for token in _BACKTICK_RE.findall(text):
            token = token.strip()
            if _SNAKE_CASE_RE.fullmatch(token) or token in valid_names:
                add(token)
        for match in _SNAKE_CASE_RE.finditer(text):
            add(match.group(1))

    for name in sorted(valid_names, key=len, reverse=True):
        for text in narratives:
            if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w.])", text):
                add(name)
                break
    return cited


def check_grounding(cited: list[str], valid_names: set[str]) -> GroundingResult:
    missing = [name for name in cited if name not in valid_names]
    present = [name for name in cited if name in valid_names]
    return GroundingResult(grounded=not missing, missing=missing, present=present)


def build_repair_prompt(missing: list[str], valid_names: list[str]) -> str:
    """Prompt for the single repair turn, in the same session."""
    return (
        "Your previous answer cited tool names that do not exist in this run: "
        f"{', '.join(missing)}. Those entries were hallucinations. "
        "Rewrite the summary citing only these real tools: "
        f"{', '.join(sorted(valid_names))}. "
        "If a risk does not involve one of those tools, describe it without "
        "inventing a tool name."
    )
