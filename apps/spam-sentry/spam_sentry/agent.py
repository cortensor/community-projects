"""OpenMinion agent: calls the read-only triage tool, then writes a short summary for a maintainer."""
from __future__ import annotations

import json
import time

from openminion import Agent, tool

from . import github
from .signals import Item, score_all

_last: dict = {}  # verdicts from the latest tool call, so the report uses the tool's numbers, not the model's
_fixture: list[Item] | None = None
_cache: dict = {}

INSTRUCTIONS = (
    "You are Spam Sentry, a careful triage assistant for open-source maintainers. "
    "Always call triage_repo first. Then write 3 to 5 short bullet points: how many items look like spam, "
    "which numbers a maintainer should look at first and why, and any pattern you see (same text, same author, bait links). "
    "If the flagged list is empty, answer with one sentence saying nothing needs a look, and stop. "
    "Copy the totals and item numbers from the tool output exactly; do not recount. Use only reasons from the tool output. Never say you labelled, closed or commented on anything: you cannot."
)


@tool(min_scope="READ_ONLY", idempotent=True)
def triage_repo(repo: str, limit: int = 20) -> str:
    """Score the newest issues and pull requests of a GitHub repo (owner/name) for bot spam. Read-only."""
    key = (repo.strip(), max(1, min(int(limit), 50)))
    if _fixture is None and key not in _cache:  # retries and repeat tool calls reuse one fetch (GitHub rate limits)
        _cache[key] = github.recent_items(*key)
    items = list(_fixture) if _fixture is not None else _cache[key]
    verdicts = score_all(items)
    _last.update(repo=repo, verdicts=verdicts)
    # Small local models miscount long lists and retell titles they were shown, so the model gets the totals
    # and only the flagged items; items labelled ok are counted, never listed.
    flagged = [v for v in verdicts if v.label != "ok"]
    return json.dumps({"totals": {k: sum(v.label == k for v in verdicts) for k in ("likely-spam", "needs-review", "ok")},
                       "flagged": [{"item": f"{'PR' if v.kind == 'pr' else 'issue'} #{v.number}", "score": v.score,
                                    "label": v.label, "reasons": v.reasons} for v in flagged]}, ensure_ascii=False)


def ok(result) -> bool:
    """A usable turn: the tool ran and the runtime did not end in an error state."""
    return bool(_last.get("verdicts")) and result.metadata.get("brain_status") != "error"


def run(repo: str, limit: int = 20, config_path: str | None = None, fixture: list[Item] | None = None, attempts: int = 3):
    """Returns (result, verdicts, tries). Retries a turn that skipped the tool or failed its closure check."""
    global _fixture
    _fixture = fixture
    with Agent(instructions=INSTRUCTIONS, tools=[triage_repo], forced_tools=["triage_repo"],
               config_path=config_path, session_id=f"spam-sentry-{repo.replace('/', '-')}-{int(time.time())}") as agent:
        # A fresh session per run: a triage should not carry memory from an earlier snapshot of the repo.
        for tries in range(1, attempts + 1):
            _last.clear()
            # Worded as a task on a named tool: "newest ..." made the freshness check treat it as a live-web question.
            result = agent.run(f"Use triage_repo on {repo} with limit {limit}, then summarize the result for the maintainer.",
                               timeout_seconds=600)
            if ok(result):
                break
    return result, _last.get("verdicts"), tries
