"""Build the open pull request fixture (ADR 0027) from one saved snapshot.

Every open pull request in the snapshot gets its activity read from GitHub (GET only, events after the snapshot's
`taken_at` dropped) and is put through `open_prs.first_look`. Those that need it get one reading of their last
maintainer message (`pr_reading`, model key needed; `--no-read` skips it and leaves `verdict` null). The fixture
keeps numbers, roles, event kinds, review states, times, the draft flag and the verdict (asks the author? quote
found?) only: no title, label, login, quote or text. The tests replay `open_prs.decide` on it offline.

The draft flag is read from GitHub when the script runs, not as of the snapshot (the snapshot of 16 December 2026
did not keep it).

    uv run python scripts/open_prs_fixture.py \\
        --snapshot state/snapshots/openminion__openminion/20261216T0622Z.json --out fixtures/open-prs-2026-12-16.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from followthrough import agents, config, open_prs, pr_activity, pr_reading
from followthrough.github import GitHub
from followthrough.spend import Spend
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 1
_SPEC = importlib.util.spec_from_file_location("follow_up_fixture", Path(__file__).with_name("follow_up_fixture.py"))
assert _SPEC and _SPEC.loader
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
dump = _BASE.dump


def drafts(client: Any, repo: str, numbers: list[int]) -> dict[int, bool]:
    """Draft flag of each pull request: one listing of the open ones, one request for each that closed since."""
    owner, name = repo.split("/", 1)
    flags = {p["number"]: bool(p.get("draft")) for p in client.open_pulls(owner, name)}
    for number in numbers:
        if number not in flags:
            flags[number] = bool(client.pull(owner, name, number).get("draft"))
    return flags


def strip(thread: dict[str, Any], bot_suffix: str, verdict: open_prs.Verdict | None) -> dict[str, Any]:
    """One pull request reduced to what `open_prs.decide` reads. `as_thread` turns it back."""
    comments = [c for c in thread.get("comments", [])
                if not c["author"].get("login", "").lower().endswith(bot_suffix.lower())]
    number = thread["number"]
    events = [e for e in thread[pr_activity.FIELD]["events"] if e["pr"] == number]
    return {"number": number, "draft": bool(thread.get("draft")),
            "posts": [_BASE._post(thread), *(_BASE._post(c) for c in comments)],
            pr_activity.FIELD: {"prs": [p for p in thread[pr_activity.FIELD]["prs"] if p["pr"] == number],
                                "events": events},
            "verdict": None if verdict is None else {"asks_author": verdict.asks_author, "quoted": verdict.quoted}}


def as_thread(item: dict[str, Any]) -> dict[str, Any]:
    """A fixture pull request in snapshot shape (no text, no login), ready for `open_prs.decide`."""
    thread = _BASE.as_thread(item)
    return {**thread, "is_pr": True, "draft": item["draft"]}


def verdict_of(item: dict[str, Any]) -> open_prs.Verdict | None:
    v = item["verdict"]
    return None if v is None else open_prs.Verdict(bool(v["asks_author"]), bool(v["quoted"]))


def build(snapshot: dict[str, Any], client: Any, policy: dict[str, Any], read: bool) -> tuple[dict[str, Any], Any]:
    now = parse_ts(snapshot["taken_at"])
    prs = [t for t in snapshot["threads"] if t.get("is_pr")]
    flags = drafts(client, snapshot["repo"], [t["number"] for t in prs])
    for thread in prs:
        thread["draft"] = flags[thread["number"]]
    open_prs.collect(client, snapshot, now, policy)
    numbers = open_prs.needs_reading(snapshot, now, policy)
    report = pr_reading.LastMessageReport()
    if read and numbers:
        models = config.load("models")
        report = pr_reading.read_last_messages(
            snapshot, numbers, root=ROOT, config_path=agents.write_agents_json(ROOT, models),
            spend=Spend(ROOT, agents.session_id(snapshot["repo"], now)), now=now, policy=policy, models=models)
    bot = pr_activity.settings(policy)["bot_suffix"]
    doc = {"schema": SCHEMA, "repo": snapshot["repo"], "as_of": snapshot["taken_at"],
           "note": "Numbers, roles, event kinds, review states, times, draft flags and verdicts only. "
                   "Built by scripts/open_prs_fixture.py.",
           "reading": report.counts(),
           "threads": [strip(t, bot, report.verdicts.get(t["number"])) for t in prs]}
    return doc, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-read", action="store_true", help="do not read last maintainer messages (no key)")
    args = parser.parse_args(argv)
    policy = config.load("policy")
    client = GitHub(policy)
    doc, report = build(json.loads(args.snapshot.read_text(encoding="utf-8")), client, policy, not args.no_read)
    client.save_cache()
    args.out.write_text(dump(doc), encoding="utf-8")
    print(f"{len(doc['threads'])} pull requests, {len(client.requests)} GET requests, "
          f"readings {json.dumps(report.counts())} -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
