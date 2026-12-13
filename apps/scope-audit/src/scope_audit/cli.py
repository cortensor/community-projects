"""Command line entry point: ``scope-audit PATH``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .report import run_audit, suggested_patch, to_json, to_markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scope-audit",
        description="Check that OpenMinion @tool declarations match what the tool code actually does.",
    )
    parser.add_argument("path", help="project directory or single .py file to audit")
    parser.add_argument("--static", action="store_true", help="skip the model review (no provider needed)")
    parser.add_argument("--agent", default=None, help="configured OpenMinion agent id to use for review")
    parser.add_argument("--review", choices=["flagged", "all", "none"], default="flagged",
                        help="which tools go to the model (default: flagged)")
    parser.add_argument("--session", default="scope-audit", help="OpenMinion session id")
    parser.add_argument("--timeout", type=float, default=300.0, help="per-tool turn timeout in seconds")
    parser.add_argument("--out", default=None, help="directory for report.md, report.json and suggested.patch")
    parser.add_argument("--debug-raw", default=None, help="directory for raw model response text")
    parser.add_argument("--fail-on", choices=["high", "medium", "low", "none"], default="high",
                        help="exit 1 when a finding at or above this severity exists (default: high)")
    args = parser.parse_args(argv)

    root = Path(args.path).resolve()
    if not root.exists():
        print(f"scope-audit: path not found: {root}", file=sys.stderr)
        return 2

    if args.static or args.review == "none":
        result = run_audit(root)
    else:
        from .judge import OpenMinionJudge

        with OpenMinionJudge(agent_id=args.agent, session_id=args.session,
                             timeout_seconds=args.timeout, debug_raw=args.debug_raw) as judge:
            result = run_audit(root, judge, review=args.review)
    result.target = args.path

    md = to_markdown(result)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(md, encoding="utf-8")
        (out / "report.json").write_text(to_json(result), encoding="utf-8")
        patch = suggested_patch(result, root)
        if patch:
            (out / "suggested.patch").write_text(patch, encoding="utf-8")
        print(f"wrote {out / 'report.md'}")
    sys.stdout.write(md)
    return result.exit_code(args.fail_on)


if __name__ == "__main__":
    raise SystemExit(main())
