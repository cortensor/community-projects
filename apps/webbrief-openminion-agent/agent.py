"""WebBrief Agent — Cortensor Hackathon #5 entry (build round 1).

A small research-briefing agent built on the OpenMinion 0.1 Python SDK.
Give it a web page and it will:
  1. fetch the page and extract readable text   (tool: fetch_page, read-only)
  2. compute text statistics and top keywords   (tool: word_stats, read-only)
  3. write a short brief and save it as a file  (tool: save_brief, local write)

Tool policy: the agent's own local tools run without interactive
confirmation. Read-only tools are declared min_scope="READ_ONLY"; the one
write tool (save_brief) is allowed by an exact-tool rule with mode "auto"
in .openminion/agents.json (action_policy). Everything else still falls
back to the default require_confirm behaviour.

Model: nvidia/nemotron-3-ultra-550b-a55b:free via OpenRouter (free tier).
Set OPENROUTER_API_KEY in your environment; never commit a key.
"""

import os

# httpx crashes if no_proxy contains bracketed IPv6 entries; httpx reads the
# lowercase variable first, so BOTH cases must be set before importing
# openminion (which pulls in httpx).
os.environ["no_proxy"] = "localhost,127.0.0.1"
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

import re
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
NOTES_DIR = PROJECT_DIR / "notes"
CONFIG_PATH = PROJECT_DIR / ".openminion" / "agents.json"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"

# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

_SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "svg"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.chunks: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip_depth:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title:
            self.title = text
        else:
            self.chunks.append(text)


def _extract_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(html)
    text = " ".join(parser.chunks)
    text = re.sub(r"\s+", " ", text).strip()
    return parser.title, text


from openminion import tool  # noqa: E402  (after env fix above)


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_page(url: str) -> str:
    """Fetch a web page and return its title and readable text (truncated)."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "WebBriefAgent/0.1 (OpenMinion; research brief)"},
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        final_url = response.geturl()
        raw = response.read(2_000_000)
    html = raw.decode("utf-8", errors="replace")
    title, text = _extract_text(html)
    truncated = text[:4500]
    return (
        f"TITLE: {title or '(no title)'}\n"
        f"URL: {final_url}\n"
        f"TEXT_CHARS: {len(text)}\n"
        f"TEXT:\n{truncated}"
    )


_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "will", "have", "has", "had", "not", "but", "all", "can", "its", "it",
    "in", "on", "of", "to", "a", "an", "is", "at", "by", "or", "as", "be",
}


@tool(min_scope="READ_ONLY", idempotent=True)
def word_stats(text: str) -> str:
    """Compute word/sentence counts, reading time, and top keywords of a text."""
    words = re.findall(r"[A-Za-z0-9']+", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    reading_min = max(1, round(len(words) / 200))
    keywords = Counter(
        w.lower() for w in words if len(w) >= 4 and w.lower() not in _STOPWORDS
    ).most_common(10)
    top = ", ".join(f"{word} ({count})" for word, count in keywords)
    return (
        f"WORDS: {len(words)}\n"
        f"SENTENCES: {len(sentences)}\n"
        f"READING_TIME_MIN: {reading_min}\n"
        f"TOP_KEYWORDS: {top}"
    )


@tool(idempotent=True)
def save_brief(title: str, body: str) -> str:
    """Save a short brief as a markdown file in the project notes folder."""
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "brief"
    path = NOTES_DIR / f"{slug}.md"
    if path.exists():
        stamp = datetime.now(timezone.utc).strftime("%H%M%S")
        path = NOTES_DIR / f"{slug}-{stamp}.md"
    content = f"# {title}\n\n{body.strip()}\n"
    path.write_text(content, encoding="utf-8")
    return f"Saved brief to {path} ({len(content)} chars)"


# --------------------------------------------------------------------------
# Agent
# --------------------------------------------------------------------------

INSTRUCTIONS = (
    "You are WebBrief, a document-processing agent. You work only from tool "
    "outputs: fetch_page gives you the live page text, so you never need to "
    "refuse for missing or stale information. When given a page to process, "
    "always work in this order: (1) call fetch_page on the URL, (2) call "
    "word_stats on the fetched text, (3) write a brief of 3 to 5 sentences "
    "based only on the fetched text and call save_brief with a short title "
    "and the brief as the body, (4) finish with a short report that quotes "
    "the WORDS value and TOP_KEYWORDS from the word_stats output and the "
    "exact file path returned by save_brief. Do not invent facts that are "
    "not in the fetched text."
)

DEFAULT_PROMPT = (
    "Process this page with your tools, step by step. "
    "Step 1: fetch_page on https://docs-v2.cortensor.network/ecosystem/hackathon-5/ "
    "Step 2: word_stats on the text returned by fetch_page. "
    "Step 3: save_brief with the title 'Cortensor Hackathon 5 Brief' and a "
    "3 to 5 sentence summary of the page (what the hackathon is and what "
    "participants must submit) as the body. "
    "Step 4: reply with the WORDS and TOP_KEYWORDS values from word_stats "
    "and the exact path returned by save_brief."
)


def main() -> int:
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("Set OPENROUTER_API_KEY in your environment first.")
        return 2

    from openminion import Agent

    prompt = " ".join(sys.argv[1:]).strip() or DEFAULT_PROMPT
    print(f"[run] provider=openrouter model={MODEL}")
    print(f"[run] prompt: {prompt}")
    with Agent(
        instructions=INSTRUCTIONS,
        tools=[fetch_page, word_stats, save_brief],
        model=MODEL,
        config_path=str(CONFIG_PATH),
        session_id="cortensor-webbrief-3",
    ) as agent:
        # The free model is slow and this workflow needs several completions
        # (fetch -> stats -> save -> report); the default 90 s turn timeout
        # is not enough, so raise it explicitly for this run.
        result = agent.run(prompt, timeout_seconds=600)
        print("[run] reply:", result.text)
        print("[run] session:", result.session_id)
    print("[run] OK - model-backed turn with real tool execution completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
