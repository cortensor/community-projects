"""OpenMinion tools exposed to the triage agent.

Every tool is a plain decorated function: OpenMinion owns exposure, policy,
approval, and the audit record, so the project never re-implements those.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from openminion import tool

from . import github
from .state import TriageState


@dataclass
class ToolContext:
    repo: str
    state: TriageState
    apply_labels: bool = False

    def __post_init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []


def build_tools(ctx: ToolContext) -> list[Callable[..., Any]]:
    @tool(min_scope="READ_ONLY", idempotent=True)
    def fetch_new_issues(limit: int = 5) -> str:
        """Fetch the newest untriaged open issues."""

        ctx.calls.append(("fetch_new_issues", {"limit": limit}))
        issues = github.list_open_issues(
            ctx.repo, limit=max(1, min(int(limit), 8)), skip=ctx.state.seen_numbers
        )
        return json.dumps({"repo": ctx.repo, "count": len(issues), "issues": issues}, ensure_ascii=False)

    @tool(idempotent=False)
    def propose_label_change(number: int, labels: list[str], reason: str) -> str:
        """Propose labels for one issue; a human must approve first."""

        ctx.calls.append(
            ("propose_label_change", {"number": number, "labels": labels, "reason": reason})
        )
        result = github.add_labels(
            ctx.repo, int(number), [str(label) for label in labels], dry_run=not ctx.apply_labels
        )
        return json.dumps(result, ensure_ascii=False)

    return [fetch_new_issues, propose_label_change]
