"""Command line for PR Saring.

Usage:
    python -m pr_saring review <owner/repo> <pr-number> [--post]
                                  [--auto-approve] [--provider NAME]
                                  [--workdir DIR]

Environment:
    PR_SARING_PROVIDER   pollinations | github-models | local | custom
    PROVIDER_BASE_URL / PROVIDER_MODEL / PROVIDER_API_KEY (overrides)
    OPENAI_COMPATIBLE_API_KEY (the key the SDK reads)
    GITHUB_TOKEN (used for github-models when no key is set)

Note: this CLI unsets no_proxy/NO_PROXY for the process. The OpenMinion
SDK's HTTP layer (httpx) mis-parses bracketed IPv6 entries in no_proxy
("InvalidURL: Invalid port: ':1]'") on this machine; external model
requests go through the egress proxy either way. See
docs/WHAT_WE_LEARNED.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# Sanitize the proxy env before any HTTP client reads it (see module doc).
os.environ.pop("no_proxy", None)
os.environ.pop("NO_PROXY", None)


def _parse_repo(value: str) -> tuple[str, str]:
    if "/" not in value:
        raise argparse.ArgumentTypeError("repo must look like owner/repo")
    owner, repo = value.split("/", 1)
    if not owner or not repo:
        raise argparse.ArgumentTypeError("repo must look like owner/repo")
    return owner, repo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pr-saring",
        description="Review a GitHub PR with the OpenMinion 0.1 SDK.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="Review one pull request.")
    review.add_argument("repo", type=_parse_repo, help="owner/repo")
    review.add_argument("number", type=int, help="pull request number")
    review.add_argument("--post", action="store_true",
                        help="Also post the review as a PR comment (asks first).")
    review.add_argument("--auto-approve", action="store_true",
                        help="Approve tool confirmations automatically.")
    review.add_argument("--provider", default=None,
                        help="Provider preset: pollinations, github-models, "
                             "local, custom (env PR_SARING_PROVIDER).")
    review.add_argument("--workdir", default=".",
                        help="Working dir for config, memory and runs.")
    args = parser.parse_args(argv)

    if args.provider:
        os.environ["PR_SARING_PROVIDER"] = args.provider
    workdir = os.path.abspath(args.workdir)
    os.makedirs(workdir, exist_ok=True)
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    from .agent import run_publish, run_review
    from .config import resolve_provider
    from .github import render_comment

    owner, repo = args.repo
    provider = resolve_provider()
    if provider["api_key"]:
        os.environ["OPENAI_COMPATIBLE_API_KEY"] = provider["api_key"]
    os.environ.setdefault("OPENMINION_HOME", workdir)

    try:
        record = run_review(owner, repo, args.number,
                            workdir=workdir, auto_approve=args.auto_approve)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"\nVerdict: {record['verdict']} "
          f"({record['findings_count']} findings, "
          f"{record['seconds']}s, model {record['model']})")
    print(f"Report: {record['paths']['review_md']}")
    print(f"JSON:   {record['paths']['review_json']}")
    run_json = os.path.join(record["run_dir"], "run.json")
    with open(run_json, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, ensure_ascii=False)

    if args.post:
        body = render_comment(record["review"], record["repo"], args.number)
        print("\nPosting the review as a PR comment (approval required)...")
        try:
            posted = run_publish(owner, repo, args.number, body,
                                 workdir=workdir,
                                 auto_approve=args.auto_approve)
            print(f"Posted ({posted['seconds']}s): {posted['reply'][:200]}")
        except Exception as exc:
            print(f"ERROR posting comment: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
