"""Build the pull request activity fixture for the follow-up rule (ADR 0026) from one saved live sweep.

Input: a snapshot and the digest of the sweep that read it. Every thread whose digest action is in
`[pr_activity] actions` gets its pull request activity read from GitHub (GET only, events after the
digest's `as_of` dropped). The fixture keeps numbers, roles, event kinds and times only: no title, label,
login or text. The tests replay the rule on it offline.

    GITHUB_TOKEN=... uv run python scripts/follow_up_fixture.py \\
        --snapshot state/snapshots/openminion__openminion/20261216T0622Z.json \\
        --digest out/2026-12-16/digest.json --out fixtures/follow-up-2026-12-16.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from followthrough import config, pr_activity
from followthrough.github import GitHub

SCHEMA = 1


def _post(item: dict[str, Any]) -> dict[str, Any]:
    return {"at": item["created_at"], "maintainer": bool(item["author"]["maintainer"])}


def strip(thread: dict[str, Any], first: dict[str, Any], bot_suffix: str) -> dict[str, Any]:
    """The thread reduced to what the rule reads: role and time of each post (opening post first, bots left
    out), the first decision, the activity. `as_thread` turns it back into the shape the rule takes."""
    comments = [c for c in thread.get("comments", [])
                if not c["author"].get("login", "").lower().endswith(bot_suffix.lower())]
    return {"number": thread["number"], "posts": [_post(thread), *(_post(c) for c in comments)],
            "first": {k: first[k] for k in ("action", "reason", "dates", "source", "waiting_on")},
            pr_activity.FIELD: thread[pr_activity.FIELD]}


def build(snapshot: dict[str, Any], digest: dict[str, Any], client: Any, policy: dict[str, Any]) -> dict[str, Any]:
    cfg = pr_activity.settings(policy)
    now = datetime.fromisoformat(digest["as_of"])
    first = {i["number"]: i for i in digest["items"] if i["action"] in cfg["actions"]}
    pr_activity.collect(client, snapshot, first, now, policy)
    threads = [strip(t, first[t["number"]], cfg["bot_suffix"]) for t in snapshot["threads"] if t["number"] in first]
    return {"schema": SCHEMA, "repo": snapshot["repo"], "as_of": digest["as_of"],
            "note": "Numbers, roles, event kinds and times only. Built by scripts/follow_up_fixture.py.",
            "threads": threads}


def as_thread(item: dict[str, Any]) -> dict[str, Any]:
    """A fixture thread in snapshot shape (no text, no login), ready for `pr_activity.revise`."""
    people = [{"created_at": p["at"], "author": {"maintainer": p["maintainer"]}} for p in item["posts"]]
    return {"number": item["number"], **people[0], "comments": people[1:], pr_activity.FIELD: item[pr_activity.FIELD]}


def dump(doc: dict[str, Any]) -> str:
    """One thread per line, so a diff of a rebuilt fixture shows which threads changed."""
    head = json.dumps({k: v for k, v in doc.items() if k != "threads"})[:-1]
    rows = ",\n".join(json.dumps(t, separators=(",", ":")) for t in doc["threads"])
    return f'{head}, "threads": [\n{rows}\n]}}\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--digest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    policy = config.load("policy")
    client = GitHub(policy)
    doc = build(json.loads(args.snapshot.read_text(encoding="utf-8")),
                json.loads(args.digest.read_text(encoding="utf-8")), client, policy)
    client.save_cache()
    args.out.write_text(dump(doc), encoding="utf-8")
    print(f"{len(doc['threads'])} threads, {len(client.requests)} GET requests -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
