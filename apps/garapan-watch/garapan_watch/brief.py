"""Render the daily brief (deterministic part) and the approval gate."""
from __future__ import annotations

from .anomalies import Anomaly
from .collectors import ProjectStatus


def render_brief(date: str, statuses: list[ProjectStatus],
                 anomalies: list[Anomaly],
                 narration: str | None = None) -> str:
    lines = [f"# Garapan Watch daily brief — {date}", ""]
    if narration:
        lines += ["## Summary", "", narration.strip(), ""]
    lines += ["## Projects", ""]
    for s in statuses:
        mark = "OK " if s.ok else "FAIL"
        lines.append(f"- [{mark}] **{s.project}** — {s.headline} "
                     f"(source: {s.source})")
    lines += ["", "## Anomalies", ""]
    if anomalies:
        for a in anomalies:
            lines.append(f"- [{a.severity.upper()}] **{a.project}** "
                         f"`{a.rule}` — {a.detail}")
    else:
        lines.append("- none")
    lines += ["", "## Approval gate", "",
              "This brief is a draft. Nothing is posted anywhere until a "
              "human approves it (`--approve` flag / interactive yes).", ""]
    return "\n".join(lines)


def approval_gate(brief: str, approve: bool, ask=input) -> str:
    """Return 'posted (stub)' only after explicit human approval.

    Posting is a stub by design: Garapan Watch drafts, the human decides,
    and any real channel integration stays outside this agent.
    """
    if not approve:
        try:
            answer = ask("Post this brief? [yes/no] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""  # no terminal / interrupted: never auto-approve
        approve = answer in ("yes", "y")
    if approve:
        print("APPROVED by human -> would post brief "
              f"({len(brief)} chars) [stub, no network call]")
        return "posted (stub)"
    print("NOT approved -> brief kept as local draft only")
    return "draft only"
