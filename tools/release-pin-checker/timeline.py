"""Print what OpenMinion did during a check: model calls by purpose, tool calls, policy decisions, the closure judge.

Reads the brain session store under OPENMINION_HOME (demo/.openminion by default). This is the local SQLite file,
not a public SDK API, so the event names can change between OpenMinion releases.

Run:  python timeline.py pins-gonka-ai_gonka-aa3c763ab814aa1af9694de76df6fe7dabd3ef50-1
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HOME = Path(os.environ.get("OPENMINION_HOME", Path(__file__).resolve().parent / "demo"))
DB = HOME / ".openminion" / "state" / "brain" / "sessions.db"
SHOWN = ("llm.call.completed", "tool.call.requested", "tool.call.completed", "policy.applied",
         "brain.closure_gate.completed", "brain.closure_gate.failed", "turn.user")


def main(session: str) -> int:
    rows = sqlite3.connect(DB).execute(
        "select timestamp, event_type, payload_json from session_events where session_id like ? order by timestamp",
        (session + "%",),
    ).fetchall()
    if not rows:
        print(f"no events for {session} in {DB}")
        return 1
    t0 = datetime.fromisoformat(rows[0][0])
    purposes: Counter[str] = Counter()
    turns = 0
    for ts, kind, payload in rows:
        if kind not in SHOWN:
            continue
        p = json.loads(payload or "{}")
        if kind == "turn.user":
            turns += 1
            t0 = datetime.fromisoformat(ts)
            print(f"--- turn {turns} at {ts[:19]} UTC")
            continue
        at = f"+{(datetime.fromisoformat(ts) - t0).total_seconds():6.1f}s"
        if kind == "brain.closure_gate.failed":
            print(at, f"closure     FAILED: {p.get('error')}")
        elif kind == "llm.call.completed":
            purposes[p.get("purpose", "?")] += 1
            u = p.get("usage") or {}
            tokens = u.get("total_tokens") or (u.get("input_tokens", 0) + u.get("output_tokens", 0)) or "?"
            print(at, f"model call  purpose={p.get('purpose')}  tokens={tokens}")
        elif kind == "tool.call.requested":
            args = json.dumps(p.get("sanitized_normalized_arguments", {}))
            print(at, f"tool call   {p.get('canonical_name')}  {args[:110]}")
        elif kind == "tool.call.completed":
            print(at, f"tool done   status={p.get('status')}")
        elif kind == "policy.applied":
            print(at, f"policy      {p.get('outcome')}: {p.get('explanation')}")
        elif kind == "brain.closure_gate.completed":
            print(at, f"closure     next_action={p.get('next_action')}  memory_use_refs={p.get('memory_use_ref_count')}")
    print(f"{turns} turn(s), model calls: {sum(purposes.values())} ({', '.join(f'{k} {v}' for k, v in purposes.items())}), events: {len(rows)}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
