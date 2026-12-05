"""Command line entry point: `release-minion --repo PATH --version v1.2.0`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from . import pipeline

console = Console()


def make_approver(mode: str):
    def approve(tool_name: str, args: dict, approval_id: str) -> bool:
        console.print(Panel(f"OpenMinion policy asks before [bold]{tool_name}[/] runs (approval {approval_id[:8]})",
                            title="approval needed", style="yellow"))
        if mode == "yes":
            console.print("operator: [green]approve[/] (--approve yes)")
            return True
        if mode == "no":
            console.print("operator: [red]deny[/] (--approve no)")
            return False
        answer = console.input("Write CHANGELOG.md? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return approve


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path.cwd())
    p.add_argument("--version", required=True, help="Version label for the new section")
    p.add_argument("--since", help="Start ref (default: latest tag before --until)")
    p.add_argument("--until", default="HEAD")
    p.add_argument("--changelog", type=Path)
    p.add_argument("--approve", choices=("ask", "yes", "no"), default="ask")
    p.add_argument("--config", help="OpenMinion agents.json path (default: OPENMINION_HOME)")
    p.add_argument("--model", help="Override model id, e.g. qwen2.5:3b")
    p.add_argument("--report", type=Path, help="Write a JSON run report here")
    args = p.parse_args(argv)

    report = pipeline.run(
        repo=args.repo.resolve(),
        version=args.version,
        since=args.since,
        until=args.until,
        changelog=args.changelog,
        approve=make_approver(args.approve),
        config_path=args.config,
        model=args.model,
        log=lambda m: console.print(f"[dim]·[/] {m}"),
    )
    if report.markdown:
        console.print(Panel(Markdown(report.markdown), title="validated release notes", style="cyan"))
    console.print(f"tools called: {', '.join(report.tool_calls) or 'none'}")
    console.print(f"CHANGELOG written: {'yes' if report.written else 'no'} | timings: {report.timings}")
    if args.report:
        args.report.write_text(json.dumps({
            "rev_range": report.rev_range, "commits": report.commits, "attempts": report.attempts,
            "grounding_ok": bool(report.grounding and report.grounding.ok),
            "uncovered": [c.short for c in (report.grounding.uncovered if report.grounding else [])],
            "written": report.written, "tool_calls": report.tool_calls, "timings": report.timings,
            "session_id": report.session_id, "invalid_replies": report.invalid_replies, "promoted_breaking": report.promoted_breaking, "publish_reply": report.publish_reply,
            "notes": report.notes.model_dump() if report.notes else None,
        }, indent=2))
    return 0 if report.written or (report.notes and args.approve == "no") else 1


if __name__ == "__main__":
    sys.exit(main())
