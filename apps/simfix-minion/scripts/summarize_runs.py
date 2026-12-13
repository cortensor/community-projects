"""Summarize the real-model runs made since a timestamp, and fill submission-draft.md.

Counts only what the harness verified (it re-runs the simulation itself), never the model's claim.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = {"gemini": "gemini-flash-latest", "groq": "openai/gpt-oss-120b",
                 "cortensor-portal": "oss-20b", "cerebras": "gpt-oss-120b"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=float, required=True)
    ap.add_argument("--provider", required=True)
    ap.add_argument("--model", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fill", default=None)
    a = ap.parse_args(argv)
    recs = []
    for f in sorted((ROOT / "runs").glob("*/record.json")):
        if f.stat().st_mtime >= a.since:
            recs.append(json.loads(f.read_text()))
    model = a.model or DEFAULT_MODEL.get(a.provider, a.provider)
    attempted = [r for r in recs if r.get("outcome") != "declined"]
    fixed = [r for r in attempted if r.get("verified_fixed")]
    by_task = {}
    for r in attempted:                      # last attempt per task counts
        by_task[r["task"]] = r
    fixed_tasks = sorted(t for t, r in by_task.items() if r.get("verified_fixed"))
    declined = [r for r in recs if r.get("outcome") == "declined"]
    day = dt.date.today().isoformat()
    line = (f"With {model} ({a.provider}), SimFix fixed {len(fixed_tasks)}/{len(by_task)} bundled tasks "
            f"in a real run on {day}, every fix re-verified by the harness"
            + (f"; the declined-patch path left {len(declined)} design(s) untouched as expected" if declined else "")
            + ".")
    rows = ["| Task | Outcome (harness) | Agent said | Patches | Seconds |", "|---|---|---|---|---|"]
    for t, r in sorted(by_task.items()):
        rep = r.get("agent_report") or {}
        n = sum(1 for c in r.get("tool_calls", []) if c.get("tool") == "propose_patch")
        rows.append(f"| {t} | {r.get('outcome')} | {rep.get('status', '-')} | {n} | {r.get('seconds')} |")
    table = "\n".join(rows)
    Path(a.out).write_text(f"# Real-model results\n\n{line}\n\n{table}\n")
    print(line)
    print(table)
    if a.fill:
        p = Path(a.fill)
        s = p.read_text()
        s = s.replace("[REAL_RUN_LINE]", line).replace("[REAL_RUN_TABLE]", table)
        p.write_text(s)


if __name__ == "__main__":
    main()
