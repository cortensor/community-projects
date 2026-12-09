"""Search a project's public GitHub issues and pull requests. No token, cached on disk."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

API = "https://api.github.com/search/issues"
CACHE_TTL_S = 6 * 3600
USER_AGENT = "smokejack-doctor"

# fetch(url, headers) -> (status, headers, body_text). Injected in tests.
Fetcher = Callable[[str, dict[str, str]], tuple[int, dict[str, str], str]]


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "smokejack" / "upstream"


def _urllib_fetch(url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read().decode("utf-8", "replace")


@dataclass
class SearchOutcome:
    query: str
    results: list[dict]
    cached: bool = False
    note: str = ""  # set when the answer is partial: rate limit, network error

    def to_dict(self) -> dict:
        return {"query": self.query, "results": self.results, "cached": self.cached, "note": self.note}


def clean_query(text: str) -> str:
    """Make free text safe to use as a GitHub search query.

    Drops search qualifiers (``repo:``, ``is:``, ...) so the model cannot widen the search
    beyond the target repo, and caps the length.
    """
    text = re.sub(r"\b\w+:\S*", " ", text)
    text = re.sub(r"[^\w\s.\-/#]", " ", text)
    return " ".join(text.split())[:200]


class UpstreamSearch:
    def __init__(
        self,
        repo: str,
        *,
        cache_dir: Path | None = None,
        fetch: Fetcher | None = None,
        ttl_s: int = CACHE_TTL_S,
        now: Callable[[], float] = time.time,
        redact: Callable[[str], str] = lambda s: s,
    ) -> None:
        self.repo = repo
        self.cache_dir = cache_dir or default_cache_dir()
        self.fetch = fetch or _urllib_fetch
        self.ttl_s = ttl_s
        self.now = now
        self.redact = redact
        self._blocked_until = 0.0  # epoch seconds; set from X-RateLimit-Reset
        self.network_calls = 0
        self.history: list[dict] = []  # every search made, for the report

    def _cache_path(self, query: str) -> Path:
        key = hashlib.sha256(f"{self.repo}\n{query}".encode()).hexdigest()[:32]
        return self.cache_dir / f"{key}.json"

    def _read_cache(self, query: str, *, allow_stale: bool = False) -> dict | None:
        path = self._cache_path(query)
        try:
            blob = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        if not allow_stale and self.now() - blob.get("fetched_at", 0) > self.ttl_s:
            return None
        return blob

    def _write_cache(self, query: str, results: list[dict]) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            self._cache_path(query).write_text(
                json.dumps({"fetched_at": self.now(), "repo": self.repo, "query": query, "results": results})
            )
        except OSError:
            pass  # a cache that cannot be written is not worth failing for

    def search(self, query: str, *, limit: int = 8) -> SearchOutcome:
        outcome = self._search(query, limit=limit)
        self.history.append(outcome.to_dict())
        return outcome

    def _search(self, query: str, *, limit: int) -> SearchOutcome:
        q = clean_query(self.redact(query))
        if not q:
            return SearchOutcome(q, [], note="empty query")
        cached = self._read_cache(q)
        if cached is not None:
            return SearchOutcome(q, cached["results"][:limit], cached=True)
        if self.now() < self._blocked_until:
            stale = self._read_cache(q, allow_stale=True)
            wait = int(self._blocked_until - self.now())
            return SearchOutcome(
                q, (stale or {}).get("results", [])[:limit], cached=stale is not None,
                note=f"GitHub search rate limit reached; retry in about {wait}s",
            )
        url = f"{API}?" + urllib.parse.urlencode(
            {"q": f"{q} repo:{self.repo}", "per_page": min(limit, 20), "sort": "updated", "order": "desc"}
        )
        headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
        self.network_calls += 1
        try:
            status, resp_headers, body = self.fetch(url, headers)
        except (OSError, urllib.error.URLError) as exc:
            stale = self._read_cache(q, allow_stale=True)
            return SearchOutcome(
                q, (stale or {}).get("results", [])[:limit], cached=stale is not None,
                note=f"network error: {type(exc).__name__}",
            )
        resp_headers = {k.lower(): v for k, v in resp_headers.items()}
        remaining = resp_headers.get("x-ratelimit-remaining")
        if status in (403, 429) or remaining == "0":
            reset = resp_headers.get("x-ratelimit-reset")
            retry_after = resp_headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                self._blocked_until = self.now() + int(retry_after)
            elif reset and reset.isdigit():
                self._blocked_until = float(reset)
            else:
                self._blocked_until = self.now() + 60
            if status in (403, 429):
                stale = self._read_cache(q, allow_stale=True)
                return SearchOutcome(
                    q, (stale or {}).get("results", [])[:limit], cached=stale is not None,
                    note="GitHub search rate limit reached (unauthenticated search allows about 10 requests a minute)",
                )
        if status != 200:
            return SearchOutcome(q, [], note=f"GitHub returned HTTP {status}")
        try:
            items = json.loads(body).get("items", [])
        except ValueError:
            return SearchOutcome(q, [], note="GitHub returned invalid JSON")
        results = [self._shape(i) for i in items[:limit]]
        self._write_cache(q, results)
        return SearchOutcome(q, results)

    @staticmethod
    def _shape(item: dict) -> dict:
        pr = item.get("pull_request")
        merged = bool(pr and pr.get("merged_at"))
        return {
            "number": item.get("number"),
            "kind": "pr" if pr else "issue",
            "title": item.get("title", ""),
            "state": "merged" if merged else item.get("state", ""),
            "url": item.get("html_url", ""),
            "updated": item.get("updated_at", ""),
        }
