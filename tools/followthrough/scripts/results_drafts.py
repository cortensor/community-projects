"""Draft the follow-up for every action row of the frozen result, once, and save the drafts next to it (ADR 0035).

Usage: uv run python scripts/results_drafts.py [--attempts 2] [--dry-run]
Reads config/pages.toml `results_file` (never rewritten) and drafts each row whose action is in
`results_draft_actions` with the drafter model of config/models.toml. The drafter sees the row's action, reason,
computed dates and the CONTRIBUTING step only: no thread text, no new GitHub request, no new sweep. A row whose draft
fails the drafter's checks is tried again, up to --attempts times. Spend is booked in the budget ledger. Writes
`results_drafts_file` only when every row has a passing draft; prints one JSON report. Needs ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from followthrough import agents, config, drafter, drafts_page
from followthrough.spend import Spend
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true", help="list the rows that would be drafted, no model call")
    args = parser.parse_args()
    pages = config.load("pages")
    results = json.loads((ROOT / pages["results_file"]).read_text(encoding="utf-8"))
    actions = pages["results_draft_actions"]
    todo = drafts_page.rows(results, actions)
    if args.dry_run:
        print(json.dumps({"rows": len(todo), "numbers": [int(r["number"]) for r in todo]}))
        return 0
    models = config.load("models")
    model = models["profiles"]["drafter"]["model"]
    started = datetime.now(UTC)
    spend = Spend(ROOT, f"results-drafts:{started:%Y%m%dT%H%M%SZ}")
    path = agents.write_agents_json(ROOT, models)
    now = parse_ts(results["as_of"])
    texts: dict[int, str] = {}
    tries: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        for attempt in range(1, args.attempts + 1):
            left = [drafts_page.decision(r) for r in todo if int(r["number"]) not in texts]
            if not left:
                break
            out = drafter.draft_all(results["repo"], left, config_path=path, spend=spend, now=now, root=ROOT,
                                    out_root=Path(tmp) / str(attempt))
            for o in out:
                if o.path is not None:
                    texts[o.number] = o.path.read_text(encoding="utf-8")
            tries.append({"attempt": attempt, "drafted": len(out), "saved": sum(1 for o in out if o.path),
                          "problems": {str(o.number): o.problems for o in out if o.problems}})
    report = {"model": model, "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "seconds": round((datetime.now(UTC) - started).total_seconds(), 1), "rows": len(todo),
              "saved": len(texts), "usd": round(spend.sweep_usd, 6), "ledger_total_usd": round(spend.total_usd, 6),
              "attempts": tries}
    try:
        doc = drafts_page.document(results, texts, actions, model, spend.sweep_usd)
    except ValueError as exc:
        report["error"] = str(exc)
        print(json.dumps(report, indent=2))
        return 1
    target = ROOT / pages["results_drafts_file"]
    target.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["written"] = pages["results_drafts_file"]
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
