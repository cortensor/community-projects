"""Real tools for BriefAgent.

- search_web: Bing HTML search (verified reachable from this VM; DuckDuckGo
  returns a 202 bot-check page and Brave returns 429 here).
- fetch_url: plain HTTP fetch + HTML-to-text, browser User-Agent.
- save_brief / list_briefs: brief storage under briefs/.

Tools return strings (or an "ERROR: ..." string) so the model can recover and
retry instead of crashing the turn.
"""

from __future__ import annotations

import gzip
import html as html_lib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from openminion import tool

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

BRIEFS_DIR = Path(__file__).resolve().parent.parent / "briefs"

# Deterministic workflow guardrails (per process = per run). The reasoning
# model otherwise loops on rephrased searches and never fetches anything.
_SEARCH_ATTEMPTS = 0
_SEARCH_SUCCESSES = 0
_FETCH_CALLS = 0
_MAX_SEARCH_ATTEMPTS = 2
_MAX_FETCH_CALLS = 5


def slugify(text: str) -> str:
    """Lowercase slug: keep alphanumerics, collapse runs of other chars to '-'."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:80] or "brief"


class _TextExtractor(HTMLParser):
    """Collect visible text, skipping script/style/noscript content."""

    _SKIP = {"script", "style", "noscript", "template"}

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        raw = "".join(self._parts)
        lines = [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def html_to_text(html_text: str) -> str:
    parser = _TextExtractor()
    parser.feed(html_text)
    return parser.text()


def _fetch(url: str, timeout: int = 30) -> tuple[int, bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,text/plain,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(2_000_000)
        if resp.headers.get("Content-Encoding") == "gzip":
            try:
                raw = gzip.decompress(raw)
            except OSError:
                pass
        return resp.status, raw, resp.headers.get("Content-Type", "")


@tool(min_scope="READ_ONLY", idempotent=True)
def search_web(query: str, count: int = 5) -> str:
    """Search the web for `query` and return up to `count` results.

    Each result is one line: "TITLE | URL | snippet". Use it to find current
    sources before fetching pages. Call it ONCE per run: a second search is
    only allowed if the first one returned an ERROR.
    """
    global _SEARCH_ATTEMPTS, _SEARCH_SUCCESSES
    if _SEARCH_SUCCESSES >= 1:
        return (
            "ERROR: you already have search results. Do NOT search again — "
            "call fetch_url on the most relevant result URLs now, then save_brief."
        )
    if _SEARCH_ATTEMPTS >= _MAX_SEARCH_ATTEMPTS:
        return (
            "ERROR: search failed twice. Do NOT search again — call fetch_url on "
            "any URL you already know for this topic, then save_brief."
        )
    _SEARCH_ATTEMPTS += 1
    print(f"[tool] search_web query={query!r}", file=sys.stderr)
    url = (
        "https://www.bing.com/search?q="
        + urllib.parse.quote(query)
        + f"&count={max(1, min(count, 10))}"
    )
    try:
        status, raw, _ = _fetch(url)
    except Exception as exc:  # noqa: BLE001 - surfaced to the model as text
        return f"ERROR: search request failed: {type(exc).__name__}: {exc}"
    if status != 200:
        return f"ERROR: search returned HTTP {status}"
    page = raw.decode("utf-8", "ignore")
    if "b_algo" not in page:
        return "ERROR: search page did not contain results (bot check?)"
    results: list[str] = []
    for block in re.findall(r'<li class="b_algo".*?</li>', page, flags=re.S):
        href = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"', block)
        title = re.search(r"<h2[^>]*>(.*?)</h2>", block, flags=re.S)
        snippet = re.search(r"<p[^>]*>(.*?)</p>", block, flags=re.S)
        if not href:
            continue
        clean_title = html_lib.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else ""
        clean_snippet = (
            html_lib.unescape(re.sub(r"<[^>]+>", "", snippet.group(1))).strip()
            if snippet
            else ""
        )
        results.append(f"{clean_title} | {href.group(1)} | {clean_snippet}")
        if len(results) >= max(1, min(count, 10)):
            break
    if not results:
        return "ERROR: no results parsed from the search page"
    _SEARCH_SUCCESSES += 1
    print(f"[tool] search_web -> {len(results)} results", file=sys.stderr)
    return "\n".join(results)


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_url(url: str, max_chars: int = 5000) -> str:
    """Fetch `url` and return its visible text (up to `max_chars` characters).

    Use it to read the most relevant search results in full before writing
    a brief. Returns an ERROR string when the page cannot be fetched.
    At most 5 fetches per run; after that, write the brief from what you have.
    """
    global _FETCH_CALLS
    if _FETCH_CALLS >= _MAX_FETCH_CALLS:
        return (
            "ERROR: fetch limit (5 pages) reached. Do NOT fetch more — write the "
            "brief from the pages you already read and call save_brief now."
        )
    _FETCH_CALLS += 1
    print(f"[tool] fetch_url url={url}", file=sys.stderr)
    try:
        status, raw, content_type = _fetch(url)
    except urllib.error.HTTPError as exc:
        return f"ERROR: HTTP {exc.code} fetching {url}"
    except Exception as exc:  # noqa: BLE001 - surfaced to the model as text
        return f"ERROR: {type(exc).__name__} fetching {url}: {exc}"
    if status != 200:
        return f"ERROR: HTTP {status} fetching {url}"
    if "text" not in content_type and "html" not in content_type:
        return f"ERROR: unsupported content type {content_type} at {url}"
    text = html_to_text(raw.decode("utf-8", "ignore"))
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n...[truncated to {max_chars} chars]"
    if not text.strip():
        return f"ERROR: no readable text at {url}"
    print(f"[tool] fetch_url -> {len(text)} chars", file=sys.stderr)
    return text


@tool(idempotent=True)
def save_brief(title: str, markdown: str) -> str:
    """Save the finished research brief as Markdown under briefs/.

    `title` becomes the file name (slugified). Returns the saved file path.
    Call this once, after searching and fetching sources.
    """
    slug = slugify(title)
    BRIEFS_DIR.mkdir(parents=True, exist_ok=True)
    path = BRIEFS_DIR / f"{slug}.md"
    print(f"[tool] save_brief title={title!r} -> {path}", file=sys.stderr)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = f"---\ntitle: {title}\ncreated: {created}\n---\n\n"
    body = markdown if markdown.startswith("#") else f"# {title}\n\n{markdown}"
    path.write_text(header + body, encoding="utf-8")
    return f"Saved to {path}"


@tool(min_scope="READ_ONLY", idempotent=True)
def list_briefs() -> str:
    """List previously saved research briefs (file path + title)."""
    if not BRIEFS_DIR.exists():
        return "No briefs saved yet."
    lines = []
    for path in sorted(BRIEFS_DIR.glob("*.md")):
        first = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                first = line[2:].strip()
                break
        lines.append(f"{path.name} — {first or '(untitled)'}")
    return "\n".join(lines) if lines else "No briefs saved yet."
