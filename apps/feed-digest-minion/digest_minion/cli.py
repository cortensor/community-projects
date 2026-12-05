"""Command-line entry point for feed-digest-minion.

Examples:
    python main.py --feeds feeds.yml
    python main.py --feeds feeds.yml --auto-approve yes   # unattended / cron
    python main.py --feeds feeds.yml --auto-approve no    # prove the gate works
"""

from __future__ import annotations

import argparse
import os
import sys

import yaml

from .agent import run_digest


def _sanitize_no_proxy() -> None:
    """Drop bracketed IPv6 literals (``[fd00::1]``) from NO_PROXY/no_proxy.

    Found the hard way (see WHAT_WE_LEARNED.md): with such an entry present,
    a provider call to ``http://127.0.0.1:11434`` fails inside the HTTP stack
    with ``InvalidURL: Invalid port: ':1]'`` -- the tail of the IPv6 entry is
    parsed as a port. The entries are irrelevant for the local providers this
    app talks to, so removing them (and saying so) is the safe workaround
    until the parser is fixed upstream.
    """
    for var in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(var)
        if not raw:
            continue
        entries = [e.strip() for e in raw.split(",")]
        kept = [e for e in entries if not (e.startswith("[") and "]" in e)]
        if len(kept) != len(entries):
            os.environ[var] = ",".join(kept)
            print(
                f"[env] removed bracketed IPv6 entries from {var} "
                "(they break local provider URLs; see WHAT_WE_LEARNED.md)",
                file=sys.stderr,
            )


def load_feed_urls(path: str) -> list[str]:
    """Read feed URLs from a YAML file (``feeds: [...]``) or plain line list."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("feeds"), list):
        return [str(u) for u in data["feeds"]]
    if isinstance(data, list):
        return [str(u) for u in data]
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="feed-digest-minion",
        description="Turn RSS/Atom feeds into an approved daily Markdown digest.",
    )
    parser.add_argument("--feeds", default="feeds.yml", help="Feed list file (YAML or line list)")
    parser.add_argument("--state", default="state.json", help="Seen-item state file")
    parser.add_argument("--out", default="digests", help="Output directory for digests")
    parser.add_argument("--agent", default=None, help="Configured OpenMinion agent id")
    parser.add_argument(
        "--auto-approve",
        choices=["yes", "no"],
        default=None,
        help="Skip the interactive approval prompt (for cron/CI). "
        "Omit it to be asked before the digest file is written.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=900,
        help="Per-turn timeout in seconds (default 900; local models can be slow)",
    )
    parser.add_argument(
        "--session",
        default=None,
        help="Session id to use (default: feed-digest-<date>). A fresh "
        "session avoids the cost of a long accumulated context.",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=12,
        help="Max new items handed to the agent per run (default 12)",
    )
    args = parser.parse_args(argv)

    _sanitize_no_proxy()
    feed_urls = load_feed_urls(args.feeds)
    if not feed_urls:
        print(f"no feeds found in {args.feeds}", file=sys.stderr)
        return 2

    report = run_digest(
        feed_urls=feed_urls,
        state_path=args.state,
        out_dir=args.out,
        agent_id=args.agent,
        auto_approve=args.auto_approve,
        timeout_seconds=args.timeout,
        session_id=args.session,
        max_items=args.max_items,
    )
    if report.feed_errors:
        print(f"[feeds] {len(report.feed_errors)} feed(s) failed", file=sys.stderr)
    if report.saved_path:
        print(f"Digest saved: {report.saved_path} ({report.included} items included)")
        return 0
    if report.new_items == 0:
        return 0
    print("No digest was saved (approval denied or the run failed).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
