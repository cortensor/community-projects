"""python -m spam_sentry owner/repo [--limit N] [--out report.md] [--fixture file.json] [--no-agent]"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import github
from .signals import Item, report, score_all


def load_fixture(path: str) -> list[Item]:
    return [Item(**x) for x in json.load(open(path, encoding="utf-8"))]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="spam_sentry", description="Read-only bot-spam triage for GitHub issues and PRs.")
    p.add_argument("repo")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--attempts", type=int, default=4, help="agent turns to try before falling back to the table alone")
    p.add_argument("--out", default="report.md")
    p.add_argument("--config", default=None, help="OpenMinion agents.json (default: ./.openminion/agents.json)")
    p.add_argument("--fixture", help="score items from a JSON file instead of the GitHub API")
    p.add_argument("--no-agent", action="store_true", help="signals only, no model call")
    a = p.parse_args(argv)
    fixture = load_fixture(a.fixture) if a.fixture else None
    t0 = time.time()
    if a.no_agent:
        verdicts, summary, meta = score_all(fixture or github.recent_items(a.repo, a.limit)), "", ""
    else:
        from openminion import ProviderError
        from .agent import run
        try:
            res, verdicts, tries = run(a.repo, a.limit, a.config, fixture, a.attempts)
        except ProviderError as exc:
            print(f"provider failed: {exc}", file=sys.stderr)
            return 1
        from .agent import ok
        if ok(res):
            summary = res.text.removeprefix("openminion:").strip()  # finding: replies arrive prefixed with the agent name
        else:
            # The table never depends on the model, so a failed turn still yields a correct report.
            verdicts = verdicts or score_all(fixture or github.recent_items(a.repo, a.limit))
            summary = f"_No agent summary: {tries} agent turns ended without a usable reply. The table below comes straight from the signals._"
        meta = f"session `{res.session_id}` · run `{res.run_id}` · {res.stats.get('llm_calls', '?')} model calls · attempt {tries}"
    md = report(a.repo, verdicts, summary)
    if meta:
        md += f"\n_OpenMinion {meta} · {time.time() - t0:.0f}s_\n"
    open(a.out, "w", encoding="utf-8").write(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
