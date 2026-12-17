"""Keyless public-web research helpers for BriefForge.

No scraping of search engines (they block this environment's egress IP),
no API keys. ``search_public`` fans out to documented, keyless JSON APIs:

- Wikipedia opensearch (general background)
- Hacker News Algolia (tech/community discussion)
- GitHub repository search (software projects)
- OpenAlex (scholarly works, best-effort: anonymously rate-limited at times)

``fetch_url`` reads one public page with the standard library only.
Both helpers are defensive: short timeouts, size caps, failures return
empty results instead of raising, so the agent can keep working.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "BriefForge/0.1 (+https://github.com/openminion/openminion)"
TIMEOUT_SECONDS = 12
MAX_FETCH_BYTES = 200_000
MAX_TEXT_CHARS = 6_000


class _TextExtractor(HTMLParser):
    """Collect visible text; drop script/style/nav noise."""

    _SKIP = {"script", "style", "noscript", "nav", "header", "footer", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self.title = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            text = data.strip()
            if text:
                self._chunks.append(text)


def _http_get_json(url: str) -> object | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as resp:
            if resp.status != 200:
                return None
            raw = resp.read(MAX_FETCH_BYTES)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def _wikipedia_search(query: str, limit: int) -> list[dict]:
    params = urllib.parse.urlencode(
        {
            "action": "opensearch",
            "search": query,
            "limit": limit,
            "format": "json",
        }
    )
    data = _http_get_json(f"https://en.wikipedia.org/w/api.php?{params}")
    if not isinstance(data, list) or len(data) < 4:
        return []
    titles, _, urls = data[1], data[2], data[3]
    return [
        {
            "title": str(t),
            "url": str(u),
            "snippet": "Wikipedia article.",
            "source": "wikipedia",
        }
        for t, u in zip(titles, urls)
        if u
    ]


def _hn_search(query: str, limit: int) -> list[dict]:
    params = urllib.parse.urlencode(
        {"query": query, "hitsPerPage": limit, "tags": "story"}
    )
    data = _http_get_json(f"https://hn.algolia.com/api/v1/search?{params}")
    if not isinstance(data, dict):
        return []
    out = []
    for hit in data.get("hits", []):
        url = hit.get("url") or (
            f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
            if hit.get("objectID")
            else ""
        )
        if not url:
            continue
        out.append(
            {
                "title": str(hit.get("title") or "Hacker News discussion"),
                "url": url,
                "snippet": (str(hit.get("comment_text") or "")[:200]).strip()
                or "Hacker News story.",
                "source": "hackernews",
            }
        )
    return out


def _github_search(query: str, limit: int) -> list[dict]:
    params = urllib.parse.urlencode({"q": query, "per_page": limit})
    data = _http_get_json(f"https://api.github.com/search/repositories?{params}")
    if not isinstance(data, dict):
        return []
    return [
        {
            "title": str(item.get("full_name") or item.get("name")),
            "url": str(item.get("html_url")),
            "snippet": (str(item.get("description") or "")[:200]).strip()
            or "GitHub repository.",
            "source": "github",
        }
        for item in data.get("items", [])
        if item.get("html_url")
    ]


def _openalex_search(query: str, limit: int) -> list[dict]:
    params = urllib.parse.urlencode({"search": query, "per-page": limit})
    data = _http_get_json(f"https://api.openalex.org/works?{params}")
    if not isinstance(data, dict):
        return []
    out = []
    for work in data.get("results", []):
        url = work.get("doi") or work.get("id", "")
        if url.startswith("https://doi.org/"):
            pass
        elif work.get("id"):
            url = work["id"]
        if not url:
            continue
        out.append(
            {
                "title": str(work.get("title") or "Scholarly work"),
                "url": str(url),
                "snippet": "OpenAlex scholarly record.",
                "source": "openalex",
            }
        )
    return out


def search_public(query: str, limit: int = 5) -> list[dict]:
    """Search keyless public sources; returns deduplicated result dicts.

    Each result: {title, url, snippet, source}. Never raises on a failed
    source: a dead source just contributes nothing.
    """
    per_source = max(2, limit // 2)
    results: list[dict] = []
    for searcher in (
        _wikipedia_search,
        _hn_search,
        _github_search,
        _openalex_search,
    ):
        try:
            results.extend(searcher(query, per_source))
        except Exception:
            continue
    seen: set[str] = set()
    deduped = []
    for item in results:
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        deduped.append(item)
    return deduped[:limit]


def fetch_url_text(url: str, max_chars: int = MAX_TEXT_CHARS) -> dict:
    """Fetch one public HTTPS page and return its title + visible text.

    Returns {url, title, text} or {url, error}. HTTPS only, 15s timeout,
    200KB cap, HTML stripped to visible text.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return {"url": url, "error": "only https URLs are fetched"}
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            if resp.status != 200:
                return {"url": url, "error": f"HTTP {resp.status}"}
            content_type = resp.headers.get("Content-Type", "")
            if "html" not in content_type and "text" not in content_type:
                return {"url": url, "error": f"unsupported type {content_type}"}
            raw = resp.read(MAX_FETCH_BYTES)
    except urllib.error.HTTPError as exc:
        return {"url": url, "error": f"HTTP {exc.code}"}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"url": url, "error": f"fetch failed: {exc}"}
    text = raw.decode("utf-8", errors="replace")
    parser = _TextExtractor()
    try:
        parser.feed(text)
    except Exception:
        return {"url": url, "error": "could not parse page"}
    title_match = re.search(
        r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL
    )
    title = (
        html_lib.unescape(re.sub(r"\s+", " ", title_match.group(1)).strip())
        if title_match
        else parsed.netloc
    )
    body = re.sub(r"\s+", " ", " ".join(parser._chunks)).strip()
    return {"url": url, "title": title, "text": body[:max_chars]}
