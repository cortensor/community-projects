"""Command line entry point: ``minion-triage run ...``.

Environment notes (learned the hard way, see WHAT_WE_LEARNED.md):

- ``OPENMINION_TURN_TIMEOUT_SECONDS`` defaults to 1800 here, and the
  shipped profiles set ``runtime.brain_turn_timeout_seconds`` to match:
  a free-tier paced provider can make one agent turn take minutes, and
  OpenMinion has separate timeout layers for the provider call, the turn
  ingress, and the brain loop (see WHAT_WE_LEARNED.md).
- ``no_proxy`` entries with bracketed IPv6 literals (e.g. ``[::1]``) make
  the provider's HTTP client fail with ``Invalid port: ':1]'``, so they are
  dropped from the variable for this process.
"""

from __future__ import annotations

import argparse
import os
import sys


def _sanitize_env(state_dir: str | None = None) -> None:
    os.environ.setdefault("OPENMINION_TURN_TIMEOUT_SECONDS", "1800")
    for key in ("no_proxy", "NO_PROXY"):
        value = os.environ.get(key)
        if value:
            kept = [p for p in value.split(",") if "[" not in p and "]" not in p]
            os.environ[key] = ",".join(kept)
    # Isolated data root per run by default. OpenMinion accumulates memory,
    # lessons and session summaries in its data root and injects them into
    # later prompts; for a batch tool that growth is pure prompt bloat (it
    # pushed this app over a 16,000-char free-tier prompt cap). Pass
    # --state-dir (or set OPENMINION_DATA_ROOT) to opt into persistence.
    if state_dir:
        os.environ["OPENMINION_DATA_ROOT"] = state_dir
    elif not os.environ.get("OPENMINION_DATA_ROOT"):
        import tempfile

        os.environ["OPENMINION_DATA_ROOT"] = tempfile.mkdtemp(
            prefix="minion-triage-state-"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="minion-triage", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Triage the open issues of a GitHub repository")
    run.add_argument("--repo", default="openminion/openminion",
                     help="owner/name (default: openminion/openminion)")
    run.add_argument("--limit", type=int, default=5, help="Max issues to fetch")
    run.add_argument("--config", default="agents.json", help="OpenMinion agents.json path")
    run.add_argument("--out", default="triage-report.md", help="Where to save the report")
    run.add_argument("--issues-file", default=None,
                     help="Offline mode: read issues JSON from this file instead of GitHub")
    run.add_argument("--yes", action="store_true",
                     help="Auto-approve the report-save tool call")
    run.add_argument("--interactive", action="store_true",
                     help="Ask on stdin before the report-save tool call")
    run.add_argument("--state-dir", default=None,
                     help="Persistent OpenMinion data root (default: isolated temp dir)")
    args = parser.parse_args(argv)
    _sanitize_env(getattr(args, "state_dir", None))

    if args.command == "run":
        from openminion import ProviderError

        from .agent import run_triage

        try:
            report = run_triage(
                args.repo,
                args.limit,
                args.config,
                args.out,
                issues_file=args.issues_file,
                auto_approve=args.yes,
                interactive=args.interactive,
            )
        except ProviderError as exc:
            print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
            return 1
        print()
        print(f"=== Triage complete: {report.repo} — {report.issue_count} issue(s) ===")
        for item in report.items:
            print(f"  [{item.priority}] #{item.number} ({item.category}) {item.title}")
        print(f"Highlights: {report.highlights}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
