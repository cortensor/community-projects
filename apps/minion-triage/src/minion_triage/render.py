"""Deterministic Markdown rendering of a :class:`TriageReport`.

The model classifies; code renders. Keeping rendering out of the model makes
the report format stable across runs and models, and makes it unit-testable
without any provider at all.
"""

from __future__ import annotations

from .models import TriageReport

_PRIORITY_ORDER = ["P0", "P1", "P2", "P3"]


def render_markdown(report: TriageReport) -> str:
    lines: list[str] = [
        f"# Issue triage — {report.repo}",
        "",
        f"{report.issue_count} open issue(s) classified by MinionTriage "
        "(OpenMinion 0.1 SDK).",
        "",
        "## Highlights",
        "",
        report.highlights,
        "",
    ]
    for priority in _PRIORITY_ORDER:
        group = [item for item in report.items if item.priority == priority]
        if not group:
            continue
        lines.append(f"## {priority}")
        lines.append("")
        for item in group:
            labels = ", ".join(item.suggested_labels) if item.suggested_labels else "—"
            flag = " · ⚠ needs info" if item.needs_info else ""
            lines.append(
                f"- **#{item.number} {item.title}** "
                f"({item.category}{flag})"
            )
            lines.append(f"  - {item.summary}")
            lines.append(f"  - Suggested labels: {labels}")
            lines.append(f"  - Why: {item.rationale}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
