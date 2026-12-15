"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pr_conformance.checklist import check_snapshot


def _load_fixture(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _snapshot_from_args(args) -> dict:
    if getattr(args, "fixture", None):
        return _load_fixture(args.fixture)
    from pr_conformance import github

    snap = github.snapshot(args.repo, args.pr)
    return {
        "pr": args.pr,
        "names": snap["names"],
        "files": snap["files"],
        "app_dir": snap["app_dir"],
        "meta": snap["meta"],
    }


def _check(snapshot: dict):
    return check_snapshot(
        pr=snapshot.get("pr"),
        names=snapshot["names"],
        files=snapshot["files"],
        app_dir=snapshot.get("app_dir"),
        extra_text=(snapshot.get("meta") or {}).get("body", ""),
    )


def _ask(title: str, payload: dict, detail: str) -> bool:
    print(f"\n[tool] {title} {detail}")
    return input("allow? [y/N] ").strip().lower() in {"y", "yes"}


def cmd_list(args) -> int:
    from pr_conformance import github

    for pr in github.list_open_pulls(args.repo, args.limit):
        print(f"#{pr['number']:<4} {pr['created_at'][:10]} {pr['author']:<18} {pr['title'][:70]}")
    return 0


def cmd_check(args) -> int:
    result = _check(_snapshot_from_args(args))
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
        return 0
    print(f"PR {result.pr}  app={result.app_dir}  files={result.file_count}")
    print(f"score {result.score}/{result.max_score}")
    for c in result.criteria:
        mark = "pass" if c.passed else "FAIL"
        print(f"  [{mark}] {c.label} ({c.weight}){'' if c.passed else ' - ' + c.detail}")
    return 0


def cmd_fixture(args) -> int:
    from pr_conformance import github

    snap = github.snapshot(args.repo, args.pr)
    payload = {
        "pr": args.pr,
        "names": snap["names"],
        "files": snap["files"],
        "app_dir": snap["app_dir"],
        "meta": snap["meta"],
    }
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {args.out} ({len(payload['names'])} files, {len(payload['files'])} bodies)")
    return 0


def cmd_review(args) -> int:
    from openminion.api import AgentOutputValidationError

    from pr_conformance.agent import build_agent
    from pr_conformance.trace import TurnTraceWriter

    snapshot = _snapshot_from_args(args)
    result = _check(snapshot)
    if args.check_only:
        print(json.dumps(result.as_dict(), indent=2))
        return 0

    if args.fixture:
        prompt = (
            f"Review the saved snapshot at {args.fixture} "
            f"(pull request #{snapshot.get('pr')}). "
            "Run check_saved_pull on that path, then return the verdict."
        )
    else:
        prompt = (
            f"Review pull request #{snapshot.get('pr')} "
            f"({snapshot.get('meta', {}).get('title', '')}) in {args.repo}. "
            "Run check_pull first, then return the verdict."
        )

    agent = build_agent(approval_callback=None if not args.save else _ask)
    trace = TurnTraceWriter(args.trace) if args.trace else None
    on_delta = trace if trace else None
    try:
        with agent:
            run = None
            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    if attempt == 0:
                        run = agent.run_stream(
                            prompt, on_delta=on_delta, timeout_seconds=args.timeout
                        )
                    else:
                        run = agent.run_stream(
                            "Your previous answer did not match the schema: "
                            f"{last_error}. Return the JSON object only, "
                            "with the exact keys and the allowed verdict values.",
                            resume=True,
                            on_delta=on_delta,
                            timeout_seconds=args.timeout,
                        )
                    break
                except AgentOutputValidationError as exc:
                    last_error = exc
            if run is None:
                raise last_error or RuntimeError("no verdict produced")
    except Exception as exc:  # noqa: BLE001 - the CLI explains the common failure
        if "config file not found" in str(exc):
            print(
                "No OpenMinion profile configured yet.\n"
                "Run: openminion setup --provider groq --model llama-3.3-70b-versatile --no-chat\n"
                "then export the provider key. The `check` command needs neither.",
                file=sys.stderr,
            )
            return 3
        raise

    verdict = run.output
    payload = verdict.model_dump() if hasattr(verdict, "model_dump") else dict(verdict)
    payload["score"] = result.score
    payload["max_score"] = result.max_score
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if trace is not None:
        trace.summary(
            pr=snapshot.get("pr"),
            verdict=payload.get("verdict"),
            score=payload["score"],
            max_score=payload["max_score"],
            run_id=run.run_id,
            session_id=run.session_id,
            events=trace.written,
        )
        trace.close()
        print(f"trace written to {trace.path} ({trace.written} events)", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pr-conformance", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list open pull requests")
    p_list.add_argument("--repo", required=True)
    p_list.add_argument("--limit", type=int, default=10)
    p_list.set_defaults(func=cmd_list)

    p_check = sub.add_parser("check", help="deterministic checklist only, no model")
    p_check.add_argument("--repo")
    p_check.add_argument("--pr", type=int)
    p_check.add_argument("--fixture")
    p_check.add_argument("--json", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_fix = sub.add_parser("fixture", help="save a pull request snapshot for offline use")
    p_fix.add_argument("--repo", required=True)
    p_fix.add_argument("--pr", type=int, required=True)
    p_fix.add_argument("--out", required=True)
    p_fix.set_defaults(func=cmd_fixture)

    p_rev = sub.add_parser("review", help="full agent review")
    p_rev.add_argument("--repo")
    p_rev.add_argument("--pr", type=int)
    p_rev.add_argument("--fixture")
    p_rev.add_argument("--check-only", action="store_true")
    p_rev.add_argument("--save", action="store_true", help="let the agent save the verdict after approval")
    p_rev.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="seconds to allow one model turn, for slow local providers",
    )
    p_rev.add_argument(
        "--trace",
        help="write the OpenMinion turn-stream to this JSONL file, one event per line",
    )
    p_rev.set_defaults(func=cmd_review)
    return parser


def main(argv: list[str] | None = None) -> int:
    from pr_conformance.github import GitHubError

    args = build_parser().parse_args(argv)
    if args.command in {"check", "review"} and not args.fixture and not (args.repo and args.pr):
        print("give --repo and --pr, or --fixture", file=sys.stderr)
        return 2
    try:
        return args.func(args)
    except GitHubError as exc:
        print(f"GitHub refused the request: {exc}", file=sys.stderr)
        print(
            "An unauthenticated request gets 60 calls an hour. Set GITHUB_TOKEN, "
            "or run the same check from a saved snapshot with --fixture.",
            file=sys.stderr,
        )
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
