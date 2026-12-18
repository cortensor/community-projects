#!/usr/bin/env python3
"""BriefSmith — a one-topic research brief agent built on the OpenMinion 0.1 SDK.

Workflow (repeatable, public data only):
  1. Code (not the model) collects verifiable facts about the topic from
     Wikipedia's public REST APIs and saves them to facts.json.
  2. An OpenMinion agent receives those facts plus two read-only tools it may
     call to fill gaps (another Wikipedia summary, or the text of a public
     web page). The model never invents a source: every claim in the brief
     must trace back to the facts file or a tool result.
  3. The agent returns a short structured brief in Markdown.

Usage:
  python briefsmith.py "Cortensor" [--out brief.md] [--session ID]

Provider/model are NOT set in code. They come from the OpenMinion agent
profile (agents.json) created by `openminion setup`, so the same script runs
against OpenRouter free models, a local Ollama model, or the Cortensor
Portal without edits.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from openminion import Agent, ProviderError, tool

WIKI_HEADERS = {"User-Agent": "BriefSmith/0.1 (OpenMinion hackathon example)"}
MAX_PAGE_CHARS = 6_000


# --------------------------------------------------------------------------
# Deterministic fact layer (plain code, stdlib only, no API keys)
# --------------------------------------------------------------------------

def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=WIKI_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_text(url: str) -> str:
    req = urllib.request.Request(url, headers=WIKI_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def wiki_summary(topic: str) -> dict:
    """Return the Wikipedia summary for the best-matching article."""
    q = urllib.parse.quote(topic.replace(" ", "_"))
    data = _get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{q}")
    return {
        "title": data.get("title", topic),
        "description": data.get("description", ""),
        "extract": (data.get("extract") or "")[:2_500],
        "url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
    }


def wiki_search(topic: str, limit: int = 5) -> list[dict]:
    """Return up to `limit` Wikipedia search hits (title + snippet + url)."""
    q = urllib.parse.quote(topic)
    data = _get_json(
        "https://en.wikipedia.org/w/api.php?action=query&list=search"
        f"&srsearch={q}&srlimit={limit}&format=json"
    )
    hits = []
    for item in data.get("query", {}).get("search", []):
        title = item.get("title", "")
        hits.append(
            {
                "title": title,
                "snippet": re.sub(r"<[^>]+>", "", item.get("snippet", "")),
                "url": "https://en.wikipedia.org/wiki/"
                + urllib.parse.quote(title.replace(" ", "_")),
            }
        )
    return hits


def gather_facts(topic: str) -> dict:
    """Collect the evidence bundle the brief must be grounded in.

    Fallback chain: exact-title summary -> summary of the top search hit.
    Errors are recorded in the bundle instead of raised, so the brief (and
    anyone reviewing facts.json) can see exactly what evidence exists.
    """
    facts: dict = {"topic": topic, "summary": None, "related": []}
    try:
        facts["related"] = wiki_search(topic)
    except Exception as exc:
        facts["related_error"] = f"{type(exc).__name__}: {exc}"
    try:
        facts["summary"] = wiki_summary(topic)
    except Exception as exc:  # network/404 -> try the top search hit instead
        facts["summary_error"] = f"{type(exc).__name__}: {exc}"
        if facts["related"]:
            top_title = facts["related"][0]["title"]
            try:
                facts["summary"] = wiki_summary(top_title)
                facts["summary_via"] = f"search fallback: {top_title}"
            except Exception as exc2:
                facts["summary_fallback_error"] = f"{type(exc2).__name__}: {exc2}"
    return facts


# --------------------------------------------------------------------------
# OpenMinion tools (read-only; the model may call these to fill gaps)
# --------------------------------------------------------------------------

@tool(min_scope="READ_ONLY", idempotent=True, tags=("read_only",))
def lookup_wikipedia(topic: str) -> str:
    """Look up the Wikipedia summary for a topic or article title."""
    try:
        s = wiki_summary(topic)
    except Exception as exc:
        return f"lookup failed: {type(exc).__name__}: {exc}"
    return json.dumps(s, ensure_ascii=False)


@tool(min_scope="READ_ONLY", idempotent=True, tags=("read_only",))
def fetch_page_text(url: str) -> str:
    """Fetch a public web page and return its visible text (truncated).

    Only http/https URLs are allowed; the result is plain text with HTML
    tags stripped, capped so a single call cannot flood the context.
    """
    if not url.startswith(("https://", "http://")):
        return "refused: only http/https URLs are allowed"
    try:
        html = _get_text(url)
    except Exception as exc:
        return f"fetch failed: {type(exc).__name__}: {exc}"
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_PAGE_CHARS]


# --------------------------------------------------------------------------
# Agent run
# --------------------------------------------------------------------------

INSTRUCTIONS = """You are BriefSmith, a research-brief writer.
You receive a FACTS block (JSON collected from Wikipedia's public APIs) and a topic.
Write a brief using ONLY the facts given or facts you obtain by calling your
read-only tools (lookup_wikipedia, fetch_page_text). Never invent a source,
date, number, or name that is not in the facts or a tool result.
If the facts are thin, call lookup_wikipedia for a related title before writing.
Output Markdown with exactly these sections:
# Brief: <topic>
## Overview        (3-5 sentences)
## Key facts       (bullet list, each fact traceable to the facts/tools)
## Sources         (bullet list of URLs actually used)
Keep it under 400 words."""


def main() -> int:
    ap = argparse.ArgumentParser(description="BriefSmith research brief agent")
    ap.add_argument("topic", help="Topic to brief, e.g. 'Cortensor'")
    ap.add_argument("--out", default=None, help="Write the brief to this file")
    ap.add_argument("--session", default="briefsmith-demo", help="Session id")
    args = ap.parse_args()

    facts = gather_facts(args.topic)
    facts_path = Path("facts.json")
    facts_path.write_text(json.dumps(facts, indent=2, ensure_ascii=False))
    print(f"[briefsmith] facts collected -> {facts_path} "
          f"(summary: {'ok' if facts.get('summary') else 'FAILED'}, "
          f"related: {len(facts.get('related', []))})", file=sys.stderr)

    prompt = (
        f"Topic: {args.topic}\n\nFACTS (JSON):\n"
        + json.dumps(facts, ensure_ascii=False)
        + "\n\nWrite the brief now."
    )

    try:
        with Agent(
            instructions=INSTRUCTIONS,
            tools=[lookup_wikipedia, fetch_page_text],
            session_id=args.session,
        ) as agent:
            result = agent.run(prompt)
    except ProviderError as exc:
        print(f"[briefsmith] provider failed: {exc}", file=sys.stderr)
        return 2

    print(result.text)
    if args.out:
        Path(args.out).write_text(result.text)
        print(f"[briefsmith] brief written -> {args.out} "
              f"(session {result.session_id})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
