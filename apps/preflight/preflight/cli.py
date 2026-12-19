"""Command line entry point: `python -m preflight <repo>`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .agent import ReviewOutcome, review_repository


def _approval_prompt_factory(auto: bool | None):
    if auto is True:
        return lambda tool_name, args, approval_id: True
    if auto is False:
        return lambda tool_name, args, approval_id: False

    def ask(tool_name: str, args: dict, approval_id: str) -> bool:
        if not sys.stdin.isatty():
            print(f"  approval needed for {tool_name} ({approval_id}) but stdin is not interactive; pass --approve to allow.")
            return False
        answer = input(f"  Allow {tool_name} once? [{approval_id}] (y/N) ").strip().lower()
        return answer in {"y", "yes"}

    return ask


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="preflight",
        description="Preflight — OpenMinion 0.1 submission-readiness reviewer (Cortensor Hackathon #5)",
    )
    parser.add_argument("repo", help="Path to the submission repository to review")
    parser.add_argument("--config", default=os.environ.get("PREFLIGHT_CONFIG", ".openminion/agents.json"),
                        help="OpenMinion agents.json path (default: .openminion/agents.json)")
    parser.add_argument("--model", default=None, help="Override the configured model")
    parser.add_argument("--out", default=None,
                        help="Write the Markdown report to this path (relative to the repo, or absolute)")
    parser.add_argument("--approve", dest="approve", action="store_true", default=None,
                        help="Allow the write_report tool once without prompting")
    parser.add_argument("--deny", dest="approve", action="store_false",
                        help="Refuse the write_report tool (dry run of the approval gate)")
    parser.add_argument("--session", default=None, help="Explicit OpenMinion session id")
    parser.add_argument("--max-attempts", type=int, default=3,
                        help="Retries for turns that end with a closure-gate structured-output failure")
    parser.add_argument("--timeout", type=float, default=240.0, help="Per-turn deadline in seconds")
    parser.add_argument("--json", action="store_true", help="Print the validated SubmissionReview JSON")
    parser.add_argument("--quiet", action="store_true", help="Hide progress lines")
    return parser


def _print_outcome(outcome: ReviewOutcome, quiet: bool) -> None:
    rev = outcome.review
    print()
    print(f"Preflight review — {rev.repo}")
    print(f"  verdict : {rev.verdict}")
    print(f"  score   : {rev.score}/100")
    print(f"  summary : {rev.summary}")
    print()
    for item in rev.criteria:
        print(f"  [{item.status.upper():4}] {item.id}")
        print(f"         evidence: {item.evidence}")
    print()
    if rev.top_fixes:
        print("  Top fixes:")
        for index, fix in enumerate(rev.top_fixes, start=1):
            print(f"    {index}. {fix}")
    print(f"  SDK usage: {rev.sdk_usage_note}")
    print()
    print(f"  session : {outcome.meta.get('session_id')}   run : {outcome.meta.get('run_id')}")
    print(f"  tokens  : {outcome.meta.get('tokens')}   llm_calls : {outcome.meta.get('llm_calls')}   tool_calls : {outcome.meta.get('tool_calls')}")
    print(f"  elapsed : {outcome.meta.get('elapsed_ms')} ms   attempts : {outcome.attempts}")
    if outcome.report_path:
        status = "written" if outcome.written else "NOT written (approval denied or write turn failed)"
        print(f"  report  : {outcome.report_path} ({status})")
    for note in outcome.notes:
        print(f"  note    : {note}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = Path(args.config).expanduser()
    if not config.is_file():
        print(f"config not found: {config}\nCopy examples/agents.example.json to .openminion/agents.json and set your provider.", file=sys.stderr)
        return 1

    def progress(message: str) -> None:
        if not args.quiet:
            print(f"· {message}", flush=True)

    print(f"Preflight {__version__} — OpenMinion 0.1 submission-readiness reviewer")
    print(f"target : {Path(args.repo).expanduser().resolve()}")
    print(f"config : {config.resolve()}")
    try:
        outcome = review_repository(
            args.repo,
            config_path=str(config),
            out_path=args.out,
            model=args.model,
            session_id=args.session,
            approve=_approval_prompt_factory(args.approve),
            max_attempts=args.max_attempts,
            timeout_seconds=args.timeout,
            on_progress=progress,
        )
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"review failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    _print_outcome(outcome, args.quiet)
    if args.json:
        print()
        print(outcome.review.model_dump_json(indent=2))
    if args.out and not outcome.written:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
