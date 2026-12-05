"""Render validated notes to a Markdown CHANGELOG section."""

from __future__ import annotations

from datetime import date

from .models import CATEGORY_ORDER, CATEGORY_TITLES, ReleaseNotes


def render_markdown(notes: ReleaseNotes, today: date | None = None) -> str:
    today = today or date.today()
    lines = [f"## {notes.version} - {today.isoformat()}", "", notes.summary.strip(), ""]
    for category in CATEGORY_ORDER:
        items = [i for i in notes.items if i.category == category]
        if not items:
            continue
        lines.append(f"### {CATEGORY_TITLES[category]}")
        for item in items:
            refs = ", ".join(f"`{c[:7]}`" for c in item.commits)
            lines.append(f"- {item.text.strip()} ({refs})")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def prepend_changelog(existing: str, section: str) -> str:
    header = "# Changelog\n"
    body = existing[len(header):].lstrip("\n") if existing.startswith(header) else existing.lstrip("\n")
    return header + "\n" + section + ("\n" + body if body else "")
