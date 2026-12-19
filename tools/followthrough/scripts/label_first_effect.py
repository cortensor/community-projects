"""What the label-first rule (ADR 0019) changes in one digest, with no model call.

Takes a saved snapshot and the reading cache as they are, decides every thread twice (`label_first` off, then on)
and prints the digest counts of both as JSON. Threads without a cached reading count as not read.
Counts only: no thread numbers, titles or text.

    uv run python scripts/label_first_effect.py state/snapshots/<owner>__<repo>/<stamp>.json
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

from followthrough import config, digest, sweep
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.readings import ReadingCache
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]


def effect(snapshot: dict, root: Path) -> dict:
    policy = config.load("policy")
    _, reused = ReadingCache(root, snapshot["repo"], policy["readings"]).split(snapshot["threads"])
    cached = {o.number: o for o in reused}
    outcomes = [cached.get(t["number"]) or ReadOutcome(t["number"], error="not_read") for t in snapshot["threads"]]
    now = parse_ts(snapshot["taken_at"])
    out: dict = {"repo": snapshot["repo"], "taken_at": snapshot["taken_at"], "open_threads": len(outcomes),
                 "cached_readings": len(cached)}
    for flag in (False, True):
        labels_cfg = {**policy["labels"], "label_first": flag}
        rows = sweep.decide_all(snapshot, ReadReport(outcomes=outcomes, session_id="effect"), now,
                                {**policy, "labels": labels_cfg})
        built = digest.build(snapshot["repo"], now, "live", "cache", rows)
        out[f"label_first_{str(flag).lower()}"] = {
            "counts": built["counts"], "read_failed": built["read_failed"],
            "source": dict(collections.Counter(str(i["source"]) for i in built["items"]))}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    print(json.dumps(effect(json.loads(args.snapshot.read_text(encoding="utf-8")), ROOT), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
