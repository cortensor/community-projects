"""BriefAgent: a research-brief agent built on the OpenMinion SDK.

Workflow per topic:
  1. search_web for current sources,
  2. fetch_url the 2-3 most relevant results,
  3. synthesize a structured Markdown brief with source URLs,
  4. save_brief to briefs/ and reply with a short summary.

The only write the agent may perform is save_brief into briefs/; the approval
callback enforces exactly that and logs it, so runs stay non-interactive.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, ProviderError

from .tools import fetch_url, list_briefs, save_brief, search_web, slugify

INSTRUCTIONS = (
    "You are BriefAgent, a research-brief agent. For the user's topic, follow "
    "this workflow:\n"
    "1. Call search_web with the topic to find current sources. Call it "
    "EXACTLY ONCE — do not search again for any reason.\n"
    "2. Call fetch_url on the 2-3 most relevant results and read them. "
    "Prefer documentation pages (docs.*, GitHub, official docs) over "
    "marketing homepages. If a fetch returns no readable text or an error, "
    "fetch the NEXT result from your search list instead of trying a new "
    "site. Fetch at most 3 pages total; never repeat a search or fetch.\n"
    "3. Synthesize a structured Markdown brief:\n"
    "   # <topic>\n"
    "   ## Summary (3-5 sentences)\n"
    "   ## Key facts (bulleted; every fact ends with its source URL)\n"
    "   ## Dates & numbers (deadlines, prices, counts — with sources)\n"
    "   ## Open questions (what the sources did not answer)\n"
    "4. Call save_brief once with the title and the full Markdown.\n"
    "5. Reply with a 2-3 sentence summary plus the saved file path.\n"
    "Rules: use only facts from pages you fetched; cite the source URL for "
    "every factual claim; say plainly what you could not verify; never invent "
    "URLs, dates, or numbers. Do NOT state background knowledge or guesses: "
    "if a fact is not in a page you fetched, put it under Open questions "
    "instead of asserting it."
)

TOOLS = [search_web, fetch_url, save_brief, list_briefs]


def approval_callback(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approve only save_brief writes; deny anything else unexpected."""
    if tool_name == "save_brief":
        print(f"[approval] {approval_id}: approved {tool_name} (briefs/ only)",
              file=sys.stderr)
        return True
    print(f"[approval] {approval_id}: DENIED unexpected {tool_name} {args}",
          file=sys.stderr)
    return False


def run_brief(
    topic: str,
    *,
    agent_id: str = "brief",
    config_path: str | Path | None = None,
    session_id: str | None = None,
    timeout_seconds: float = 600,
) -> str:
    """Run one brief end-to-end and return the agent's final reply text."""
    cfg = Path(config_path) if config_path else Path(__file__).resolve().parent.parent / "agents.json"
    # Fresh session per run: reusing a session id from a failed run reloads its
    # persisted working state, whose token budget is already exhausted, and the
    # next run fails the budget check before the first model call. The brief
    # files (via list_briefs) are the durable memory, not the session.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    sid = session_id or f"brief-{slugify(topic)}-{stamp}"
    try:
        with Agent(
            config_path=str(cfg),
            agent_id=agent_id,
            instructions=INSTRUCTIONS,
            tools=TOOLS,
            forced_tools=["search_web"],
            session_id=sid,
        ) as agent:
            result = agent.run(
                f"Research this topic and save a brief: {topic}",
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
            )
    except ProviderError as exc:
        raise RuntimeError(f"provider failed: {exc.code}: {exc.message}") from exc
    return result.text
