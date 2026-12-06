"""Deterministic Markdown rendering of a triage report.

The model classifies; this module owns the layout, so a rerun of the same
structured answer always produces the same report text.
"""

from __future__ import annotations

from typing import Any

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
BADGES = {"critical": "🟥 critical", "high": "🟧 high", "medium": "🟨 medium", "low": "🟩 low"}
KIND_BADGES = {
    "bug": "bug",
    "feature": "feature",
    "docs": "docs",
    "question": "question",
    "chore": "chore",
}


def sort_triage(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: (
            SEVERITY_ORDER.get(str(item.get("severity", "low")), 9),
            -int(item.get("number", 0)),
        ),
    )


def render_report(report: dict[str, Any], *, repo: str, generated_at: str) -> str:
    issues = sort_triage(list(report.get("issues") or []))
    lines: list[str] = []
    lines.append(f"# Triage brief — {repo}")
    lines.append("")
    lines.append(f"Generated: {generated_at}")
    lines.append(f"Open issues reviewed: {len(issues)}")
    lines.append("")
    lines.append(f"**Start here:** #{report.get('top_priority')}  ")
    lines.append(f"**Summary:** {report.get('summary', '').strip()}")
    lines.append("")
    lines.append("| Issue | Kind | Area | Severity | Needs repro | Suggested labels |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for item in issues:
        labels = ", ".join(item.get("suggested_labels") or []) or "—"
        lines.append(
            "| #{number} | {kind} | {area} | {severity} | {needs} | {labels} |".format(
                number=item.get("number"),
                kind=KIND_BADGES.get(str(item.get("kind")), str(item.get("kind"))),
                area=item.get("area") or "—",
                severity=BADGES.get(str(item.get("severity")), str(item.get("severity"))),
                needs="yes" if item.get("needs_info") else "no",
                labels=labels,
            )
        )
    lines.append("")
    lines.append("## Detail")
    lines.append("")
    for item in issues:
        duplicate = item.get("duplicate_of")
        lines.append(f"### #{item.get('number')} — {item.get('one_line', '').strip()}")
        lines.append("")
        lines.append(f"- Kind: {item.get('kind')} · Area: {item.get('area')} · Severity: {item.get('severity')}")
        if duplicate:
            lines.append(f"- Possible duplicate of: #{duplicate}")
        if item.get("needs_info"):
            lines.append("- Needs a reproduction before a fix can be scoped")
        lines.append(f"- Next action: {str(item.get('next_action', '')).strip()}")
        lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "Produced by `minion-triage`, an OpenMinion 0.1 Python SDK agent. "
        "Classification is model-generated; the report layout is deterministic."
    )
    lines.append("")
    return "\n".join(lines)


def render_followup(issue_number: int, draft: str) -> str:
    return (
        f"## Draft maintainer reply for #{issue_number}\n\n"
        f"{draft.strip()}\n\n"
        "---\n\n"
        "Drafted by `minion-triage followup` in the same OpenMinion session as the triage run.\n"
    )
