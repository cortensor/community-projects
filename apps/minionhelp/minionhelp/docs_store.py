"""Docs snapshot search + live fetch for MinionHelp.

The snapshot (``docs/``) is a build-time fetch of the OpenMinion and
Cortensor docs — 42 pages, fetched 2026-12-04, listed in
``docs/index.json``. Search is deterministic keyword scoring (no model
needed): title matches weigh 3x, body term frequency weighs 1x.
``fetch_doc`` re-fetches a page live with a browser User-Agent (urllib's
default UA is blocked by some hosts) and returns plain text.
"""

from __future__ import annotations

import http.client
import json
import re
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0"
SNIPPET_CHARS = 4000

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "for", "with", "and", "or", "how", "do", "i",
    "what", "why", "when", "where", "which", "can", "should", "does",
    "it", "its", "this", "that", "my", "me", "we", "you", "your", "by",
    "as", "at", "from", "into", "about", "please", "tell",
}

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9_.\-]*", text.lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 1]


class DocsStore:
    """Searchable view over the local docs snapshot."""

    def __init__(self, docs_dir: Path | None = None) -> None:
        self.docs_dir = Path(docs_dir) if docs_dir else DOCS_DIR
        self._pages: list[dict] | None = None

    def _load(self) -> list[dict]:
        if self._pages is not None:
            return self._pages
        manifest_path = self.docs_dir / "index.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        pages = []
        for entry in manifest:
            path = self.docs_dir / (entry["id"] + ".md")
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            pages.append({**entry, "text": text})
        self._pages = pages
        return pages

    def search(self, query: str, top_n: int = 5) -> list[dict]:
        """Return the top matching snapshot pages for a query.

        Each hit: ``{id, url, title, score, snippet}``. Empty query returns
        an empty list. Matching is deterministic; no model is involved.
        """
        terms = _tokens(query)
        if not terms:
            return []
        hits = []
        for page in self._load():
            title = page["title"].lower()
            body = page["text"].lower()
            score = 0
            for term in terms:
                score += 3 * title.count(term)
                score += body.count(term)
            if score <= 0:
                continue
            snippet = _snippet(page["text"], terms)
            hits.append({
                "id": page["id"],
                "url": page["url"],
                "title": page["title"],
                "score": score,
                "snippet": snippet,
            })
        hits.sort(key=lambda h: (-h["score"], h["id"]))
        return hits[:top_n]

    def page_text(self, page_id: str) -> str:
        for page in self._load():
            if page["id"] == page_id:
                return page["text"]
        raise KeyError(f"unknown snapshot page {page_id!r}")

    def page_text_by_url(self, url: str) -> str | None:
        """Full snapshot text for a URL, or None when it is not snapshotted.

        Trailing slashes are normalised: the model fetches
        ``.../cortensor`` and ``.../cortensor/`` interchangeably.
        Used by ``fetch_doc`` as the fallback when the live fetch fails
        (see WHAT_WE_LEARNED #15).
        """
        want = (url or "").rstrip("/")
        for page in self._load():
            if (page.get("url") or "").rstrip("/") == want:
                return page["text"]
        return None

    def versions_mentioned(self) -> list[str]:
        """All distinct OpenMinion versions named anywhere in the snapshot."""
        found: set[str] = set()
        for page in self._load():
            found.update(re.findall(r"0\.1\.\d+", page["text"]))
        return sorted(found)


def _snippet(text: str, terms: list[str], width: int = 240) -> str:
    for line in text.splitlines():
        # Snapshot pages carry a "Source: <url>" header line; it is
        # provenance, not content — never use it as the snippet.
        if line.strip().lower().startswith("source:"):
            continue
        low = line.lower()
        if any(t in low for t in terms) and len(line.strip()) > 20:
            line = line.strip()
            return line[:width] + ("..." if len(line) > width else "")
    flat = " ".join(text.split())
    return flat[:width] + ("..." if len(flat) > width else "")


def fetch_doc_live(url: str, timeout: float = 30.0) -> str:
    """Fetch a docs URL live and return plain text (max ~4000 chars).

    Only http(s) URLs are fetched. Raises ValueError for other schemes and
    propagates network errors to the caller — except for a truncated body:
    openminion.com closes the connection mid-body on large pages
    (``IncompleteRead`` with most of the page already read), and the
    partial bytes are the page, so they are used when they decode to
    real text (see WHAT_WE_LEARNED #15).
    """
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"refusing to fetch non-http URL: {url!r}")
    req = Request(url, headers={"User-Agent": UA})
    try:
        with build_opener(ProxyHandler()).open(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", "replace")
    except http.client.IncompleteRead as exc:
        partial = (exc.partial or b"").decode("utf-8", "replace")
        if len(partial.strip()) < 500:
            raise
        html = partial
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    art = soup.find("article") or soup.find("main") or soup.body
    if art is None:
        return ""
    for tag in art.find_all(["script", "style", "nav"]):
        tag.decompose()
    text = re.sub(r"\n{3,}", "\n\n", art.get_text("\n", strip=True))
    if len(text) > SNIPPET_CHARS:
        text = text[:SNIPPET_CHARS] + "\n... [truncated]"
    return text
