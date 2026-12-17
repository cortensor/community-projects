"""BriefForge agent: tools, approval policy, and the OpenMinion Agent factory.

Workflow (the agent's own, written for this project):
  1. Split the topic into 3-5 search angles.
  2. ``search_web`` each angle; ``fetch_url`` the 2-4 most promising pages.
  3. ``save_note`` for key evidence, with its source URL.
  4. ``recall_notes`` for related findings from earlier runs.
  5. Synthesize: every key finding cites at least one fetched source URL.
  6. ``finalize_brief`` writes the brief markdown (human approval gate).
  7. Final message: the ResearchBrief as one JSON object.

Approval policy (the human-approval building block): the OpenMinion
default policy asks for confirmation before non-read-only tools run. The
callback auto-approves routine, reversible ``save_note`` writes, but
``finalize_brief`` — the step that publishes the brief — always asks the
human, unless ``BRIEFFORGE_AUTO_APPROVE=1`` is set (verification runs;
each auto-approval is logged).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from openminion import Agent, tool

from . import memory, webtools
from .models import ResearchBrief

WORKSPACE = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = WORKSPACE / "data"
DEFAULT_BRIEFS_DIR = WORKSPACE / "briefs"
DEFAULT_CONFIG = WORKSPACE / "agents.json"
DEFAULT_MODEL = "gemini-flash-lite-latest"

_data_dir = DEFAULT_DATA_DIR
_briefs_dir = DEFAULT_BRIEFS_DIR


def configure(data_dir: str | Path | None = None, briefs_dir: str | Path | None = None) -> None:
    """Set where notes and briefs live (tools read these module globals)."""
    global _data_dir, _briefs_dir
    if data_dir is not None:
        _data_dir = Path(data_dir)
    if briefs_dir is not None:
        _briefs_dir = Path(briefs_dir)


def _notes_path() -> Path:
    return _data_dir / "notes.json"


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "brief"


@tool(min_scope="READ_ONLY", idempotent=True)
def search_web(query: str, max_results: int = 5) -> str:
    """Search keyless public sources (Wikipedia, Hacker News, GitHub, OpenAlex).

    Returns one JSON list of {title, url, snippet, source}. Use several
    angles per topic; then fetch_url the most promising pages.
    """
    results = webtools.search_public(query, limit=max(1, min(int(max_results), 10)))
    if not results:
        return json.dumps({"query": query, "results": [], "note": "no results"})
    return json.dumps({"query": query, "results": results}, ensure_ascii=False)


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_url(url: str) -> str:
    """Fetch one public HTTPS page; returns {url, title, text} as JSON.

    Text is capped at ~6000 chars. Prefer primary sources and pages found
    by search_web. Only the fetched text counts as evidence for findings.
    """
    result = webtools.fetch_url_text(url)
    return json.dumps(result, ensure_ascii=False)


@tool(idempotent=True)
def save_note(title: str, content: str, source_url: str = "") -> str:
    """Save one evidence note to persistent memory (data/notes.json).

    Routine, reversible local write. Call once per key piece of evidence,
    with the source URL it came from, so later runs can recall it.
    """
    note = memory.save_note(_notes_path(), title, content, source_url)
    return json.dumps({"saved": True, "id": note["id"], "title": note["title"]})


@tool(min_scope="READ_ONLY", idempotent=True)
def recall_notes(query: str, limit: int = 5) -> str:
    """Search notes saved by earlier runs for anything about the query.

    Returns matching notes with their source URLs. Check this before
    researching, so work is not repeated.
    """
    notes = memory.recall_notes(_notes_path(), query, limit=max(1, min(int(limit), 10)))
    return json.dumps({"query": query, "notes": notes}, ensure_ascii=False)


@tool(idempotent=True)
def finalize_brief(markdown: str, filename: str = "") -> str:
    """Write the finished brief markdown to briefs/<slug>.md.

    This is the publishing step and it goes through human approval: the
    operator sees the draft before the file is written. The markdown must
    contain every key finding with its source links.
    """
    raw_name = (filename or "").strip()
    if raw_name.lower().endswith((".md", ".markdown")):
        raw_name = raw_name.rsplit(".", 1)[0]
    name = _slug(raw_name) if raw_name else _slug(markdown.splitlines()[0] if markdown else "brief")
    path = _briefs_dir / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    return json.dumps({"written": str(path)})


def approval_callback(tool_name: str, tool_args: dict, approval_id: str) -> bool:
    """Human-approval gate for tool runs.

    - ``save_note``: routine reversible local write, auto-approved.
    - ``finalize_brief``: publishing step, always asks the human unless
      BRIEFFORGE_AUTO_APPROVE=1 (verification runs; logged).
    - anything else: ask the human.
    """
    auto = os.environ.get("BRIEFFORGE_AUTO_APPROVE") == "1"
    if auto:
        print(f"[approval] auto-granted for {tool_name} ({approval_id})", file=sys.stderr)
        return True
    if tool_name == "save_note":
        return True
    if tool_name == "finalize_brief":
        draft = str(tool_args.get("markdown", ""))[:2000]
        print("\n--- brief draft awaiting approval ---", file=sys.stderr)
        print(draft, file=sys.stderr)
        print("--- end of draft ---", file=sys.stderr)
        answer = input("Write this brief to disk? [y/N] ").strip().lower()
        return answer in ("y", "yes")
    answer = input(f"Approve tool call {tool_name} {tool_args}? [y/N] ").strip().lower()
    return answer in ("y", "yes")


INSTRUCTIONS = """You are BriefForge, a research-brief agent. Your job: turn one topic
into a short, sourced research brief. Follow this workflow every time.

1. Recall: call recall_notes with the topic to reuse earlier findings.
2. Plan 3-5 search angles for the topic and call search_web for each.
3. Fetch the 2-4 most promising pages with fetch_url. Only fetched pages
   count as evidence; search snippets alone do not.
4. Save each key piece of evidence with save_note (title, content, source_url).
5. Synthesize the brief. EVERY key finding must cite at least one fetched
   source URL. Do not invent facts, numbers, or citations. If something
   could not be verified, say so in the limitations.
6. Call finalize_brief with the full brief as markdown (title, executive
   summary, key findings with source links, open questions, limitations).
   This step asks a human for approval before writing.
7. FINAL MESSAGE RULE — the most important step. After finalize_brief
   returns, your reply must contain ONLY the JSON object. Start your
   reply with { and end with }. Do not write any markdown, greeting,
   summary, or explanation, and do not repeat the brief — it is already
   saved and the user will read the JSON. Exact shape:
   {"topic": "...", "executive_summary": "...",
    "key_findings": [{"claim": "...", "citations": ["https://..."]}],
    "sources": [{"title": "...", "url": "https://..."}],
    "open_questions": ["..."], "limitations": ["..."]}

Be concise and reliable. A short brief with verified sources beats a long
one with guesses."""


def build_agent(
    config_path: str | Path = DEFAULT_CONFIG,
    model: str = DEFAULT_MODEL,
    session_id: str | None = None,
) -> Agent:
    """Build the BriefForge agent on the OpenMinion Python SDK."""
    return Agent(
        instructions=INSTRUCTIONS,
        output_type=ResearchBrief,
        model=model,
        tools=[search_web, fetch_url, save_note, recall_notes, finalize_brief],
        config_path=str(config_path),
        name="briefforge",
        session_id=session_id,
    )
