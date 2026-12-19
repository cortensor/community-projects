"""Read-only GitHub client and snapshot builder.

Every request goes through `GitHub._get`, and `GitHub.request` refuses any method other than
GET before a request object is even built. The token comes from the environment variable named
in config (`github.token_env`); it is held in memory only, never written to the cache, the
snapshot, logs or any model prompt. Conditional requests (ETag / If-None-Match) keep repeat
sweeps cheap: a 304 reply is served from the local cache and does not count against the rate limit.
When the rate limit is used up the client stops with `RateLimited`, unless a wait budget is set
(`github.rate_limit_wait_s`, or the environment variable named in `github.rate_limit_wait_env`): then it
sleeps until GitHub's reset time plus a margin and asks again, until the budget is spent (ADR 0029).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .config import ROOT, load, t

READ_METHOD = "GET"
SNAPSHOT_SCHEMA = 1
_NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')
# Compare statuses meaning "the merge commit is already part of the release tag".
_IN_RELEASE = {"behind", "identical"}

Opener = Callable[..., Any]


class GitHubError(Exception):
    """A GitHub call failed in a way the sweep should report."""

    status: int | None = None  # HTTP status when GitHub answered with an error


class WriteRefused(GitHubError):
    """Something asked the read-only client to send a non-GET request."""


class RateLimited(GitHubError):
    """GitHub said the rate limit is used up. `wait` = seconds until it is worth asking again (None = unknown)."""

    wait: float | None = None


def rate_limit_message(reset: str | None, now: datetime | None = None) -> str:
    """When the used-up rate limit comes back, as UTC time and minutes from `now` (header = epoch seconds)."""
    try:
        at = datetime.fromtimestamp(int(reset or ""), UTC)
    except ValueError:
        return t("github.rate_limited", reset="?", minutes="?")
    minutes = max(0, -(-int((at - (now or datetime.now(UTC))).total_seconds()) // 60))
    return t("github.rate_limited", reset=at.strftime("%H:%M"), minutes=minutes)


def wait_seconds(headers: Any, now: float, margin: float) -> float | None:
    """Seconds to wait before asking again after a rate-limit reply, or None when the reply says nothing usable.

    `Retry-After` (secondary limits) wins; otherwise `X-RateLimit-Reset` (epoch seconds) when the remaining count is 0."""
    retry = headers.get("Retry-After")
    if retry and retry.strip().isdigit():
        return int(retry) + margin
    if headers.get("X-RateLimit-Remaining") == "0":
        try:
            return max(0.0, int(headers.get("X-RateLimit-Reset") or "") - now) + margin
        except ValueError:
            return None
    return None


def is_maintainer(login: str, association: str, policy: Mapping[str, Any]) -> bool:
    """Maintainer = author_association in the configured set, or login in maintainers_extra."""
    roles = policy["roles"]
    if association in roles["maintainer_associations"]:
        return True
    extra = {name.lower() for name in roles["maintainers_extra"]}
    return login.lower() in extra


class GitHub:
    """GET-only GitHub REST client with an on-disk ETag cache and Link-header paging."""

    def __init__(
        self,
        policy: Mapping[str, Any] | None = None,
        *,
        env: Mapping[str, str] | None = None,
        opener: Opener | None = None,
        root: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.policy = policy if policy is not None else load("policy")
        gh = self.policy["github"]
        self.api_base = gh["api_base"].rstrip("/")
        self.per_page = int(gh["per_page"])
        self.timeout = float(gh["timeout_s"])
        self.max_pages = int(gh["max_pages"])
        self.parallel = max(1, int(gh["parallel_reads"]))
        self.root = root or ROOT
        self.cache_path = self.root / gh["etag_cache"]
        environ = env if env is not None else os.environ
        self._token = environ.get(gh["token_env"], "")
        wait_env = gh.get("rate_limit_wait_env", "")
        self.wait_budget = float((environ.get(wait_env) if wait_env else None) or gh.get("rate_limit_wait_s", 0))
        self.wait_margin = float(gh.get("rate_limit_margin_s", 0))
        self.waited = 0.0  # seconds slept on rate limits in this run
        self._sleep, self._clock = sleep, clock
        self._wait_lock = threading.Lock()
        self._open = opener or urllib.request.urlopen
        self._cache: dict[str, dict[str, Any]] = self._load_cache()
        self.requests: list[tuple[str, str, int]] = []  # (method, path, status) — method log for metrics

    def __repr__(self) -> str:  # never show the token
        return f"GitHub(api_base={self.api_base!r}, token={'set' if self._token else 'unset'})"

    # -- cache -------------------------------------------------------------
    def _load_cache(self) -> dict[str, dict[str, Any]]:
        try:
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._cache), encoding="utf-8")
        os.replace(tmp, self.cache_path)

    # -- transport ---------------------------------------------------------
    def _headers(self, url: str) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"followthrough/{__version__}",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        cached = self._cache.get(url)
        if cached and cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        return headers

    def request(self, method: str, url: str) -> tuple[Any, str | None]:
        """Send one request; only GET is allowed. Returns (json body, next-page url).

        A rate-limit reply is retried after the reset time while the wait budget lasts."""
        if method.upper() != READ_METHOD:
            raise WriteRefused(t("github.write_refused", method=method))
        while True:
            try:
                return self._request_once(url)
            except RateLimited as err:
                if not self._wait(err.wait):
                    raise

    def _wait(self, seconds: float | None) -> bool:
        """Sleep `seconds` if the budget allows; False = give up. One thread at a time, so parallel reads share the budget."""
        if seconds is None:
            return False
        with self._wait_lock:
            if self.waited + seconds > self.wait_budget:
                return False
            self.waited += seconds
            self._sleep(seconds)
        return True

    def _request_once(self, url: str) -> tuple[Any, str | None]:
        req = urllib.request.Request(url, headers=self._headers(url), method=READ_METHOD)
        path = urllib.parse.urlsplit(url).path
        try:
            with self._open(req, timeout=self.timeout) as resp:
                status = getattr(resp, "status", 200)
                body = json.loads(resp.read().decode("utf-8") or "null")
                link = resp.headers.get("Link", "")
                etag = resp.headers.get("ETag")
        except urllib.error.HTTPError as err:
            self.requests.append((READ_METHOD, path, err.code))
            if err.code == 304 and url in self._cache:
                cached = self._cache[url]
                return cached["body"], cached.get("next")
            wait = wait_seconds(err.headers, self._clock(), self.wait_margin) if err.code in (403, 429) else None
            if wait is not None:
                limited = RateLimited(rate_limit_message(err.headers.get("X-RateLimit-Reset")))
                limited.wait = wait
                raise limited from None
            failure = GitHubError(t("github.http_error", status=err.code, path=path))
            failure.status = err.code
            raise failure from None
        self.requests.append((READ_METHOD, path, status))
        match = _NEXT_LINK.search(link or "")
        nxt = match.group(1) if match else None
        if etag:
            self._cache[url] = {"etag": etag, "body": body, "next": nxt}
        return body, nxt

    def each(self, read: Callable[[Any], Any], items: Iterable[Any]) -> list[Any]:
        """`read(item)` for every item, `[github] parallel_reads` at once, results in the order of `items`.

        The requests stay GET and go through `request`, so every one is in the method log."""
        if self.parallel == 1:  # no thread at all: the in-browser check runs where threads cannot start (ADR 0034)
            return [read(item) for item in items]
        with ThreadPoolExecutor(max_workers=self.parallel) as pool:
            return list(pool.map(read, items))

    def _get(self, path: str, **params: Any) -> Any:
        url = f"{self.api_base}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        return self.request(READ_METHOD, url)[0]

    def _get_all(self, path: str, **params: Any) -> list[Any]:
        url: str | None = f"{self.api_base}{path}?{urllib.parse.urlencode({**params, 'per_page': self.per_page})}"
        items: list[Any] = []
        pages = 0
        while url:
            if pages >= self.max_pages:
                raise GitHubError(t("github.too_many_pages", pages=pages, path=path))
            body, url = self.request(READ_METHOD, url)
            items.extend(body or [])
            pages += 1
        return items

    # -- endpoints (PRD §4.5) ---------------------------------------------
    def open_threads(self, owner: str, repo: str) -> list[dict[str, Any]]:
        """Open issues and pull requests (the issues endpoint returns both)."""
        return self._get_all(f"/repos/{owner}/{repo}/issues", state="open")

    def open_pulls(self, owner: str, repo: str) -> list[dict[str, Any]]:
        """Open pull requests (number, draft flag)."""
        return self._get_all(f"/repos/{owner}/{repo}/pulls", state="open")

    def issue(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        """One issue or pull request (author, author_association, created_at)."""
        return self._get(f"/repos/{owner}/{repo}/issues/{number}") or {}

    def comments(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return self._get_all(f"/repos/{owner}/{repo}/issues/{number}/comments")

    def timeline(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return self._get_all(f"/repos/{owner}/{repo}/issues/{number}/timeline")

    def reviews(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return self._get_all(f"/repos/{owner}/{repo}/pulls/{number}/reviews")

    def review_comments(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return self._get_all(f"/repos/{owner}/{repo}/pulls/{number}/comments")

    def pull_commits(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return self._get_all(f"/repos/{owner}/{repo}/pulls/{number}/commits")

    def releases(self, owner: str, repo: str) -> list[dict[str, Any]]:
        return self._get(f"/repos/{owner}/{repo}/releases", per_page=self.per_page) or []

    def pull(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        return self._get(f"/repos/{owner}/{repo}/pulls/{number}") or {}

    def compare_status(self, owner: str, repo: str, base: str, head: str) -> str:
        quoted = f"{urllib.parse.quote(base, safe='')}...{urllib.parse.quote(head, safe='')}"
        return (self._get(f"/repos/{owner}/{repo}/compare/{quoted}") or {}).get("status", "")

    # -- snapshot ----------------------------------------------------------
    def _person(self, user: Mapping[str, Any] | None, association: str) -> dict[str, Any]:
        login = (user or {}).get("login", "")
        return {"login": login, "association": association,
                "maintainer": is_maintainer(login, association, self.policy)}

    def _linked_prs(self, owner: str, repo: str, number: int, release_tag: str | None) -> list[dict[str, Any]]:
        linked: list[dict[str, Any]] = []
        seen: set[int] = set()
        for event in self.timeline(owner, repo, number):
            source = (event.get("source") or {}).get("issue") or {}
            if event.get("event") != "cross-referenced" or "pull_request" not in source:
                continue
            src_repo = (source.get("repository") or {}).get("full_name", f"{owner}/{repo}")
            if src_repo.lower() != f"{owner}/{repo}".lower() or source["number"] in seen:
                continue
            seen.add(source["number"])
            pr = self.pull(owner, repo, source["number"])
            sha = pr.get("merge_commit_sha") if pr.get("merged") else None
            in_release = None
            if sha and release_tag:
                in_release = self.compare_status(owner, repo, release_tag, sha) in _IN_RELEASE
            linked.append({"number": source["number"], "merged": bool(pr.get("merged")),
                           "merge_commit_sha": sha, "in_latest_release": in_release})
        return linked

    def latest_release(self, owner: str, repo: str) -> dict[str, Any] | None:
        """The newest published, non-draft release as {tag, published_at}, or None."""
        published = [r for r in self.releases(owner, repo) if not r.get("draft") and r.get("published_at")]
        latest = max(published, key=lambda r: r["published_at"], default=None)
        return {"tag": latest["tag_name"], "published_at": latest["published_at"]} if latest else None

    def thread(self, owner: str, repo: str, item: Mapping[str, Any], release: Mapping[str, Any] | None
               ) -> dict[str, Any]:
        """One issue or pull request from the issues endpoint, as a snapshot thread."""
        labels = [lab["name"] for lab in item.get("labels", [])]
        comments = [] if not item.get("comments") else self.comments(owner, repo, item["number"])
        awaiting = self.policy["labels"]["awaiting_release"]
        return {
            "number": item["number"],
            "title": item.get("title", ""),
            "is_pr": "pull_request" in item,
            "draft": bool(item.get("draft")),
            "labels": labels,
            "author": self._person(item.get("user"), item.get("author_association", "NONE")),
            "created_at": item["created_at"],
            "updated_at": item["updated_at"],
            "body": item.get("body") or "",
            "comments": [{"id": c["id"], "created_at": c["created_at"], "body": c.get("body") or "",
                          "author": self._person(c.get("user"), c.get("author_association", "NONE"))}
                         for c in comments],
            "linked_prs": (self._linked_prs(owner, repo, item["number"], release and release["tag"])
                           if awaiting in labels else []),
        }

    def snapshot(self, owner: str, repo: str, now: datetime, numbers: set[int] | None = None) -> dict[str, Any]:
        """Read every open thread (or only `numbers`) into one plain-JSON snapshot."""
        release = self.latest_release(owner, repo)
        threads = self.each(lambda item: self.thread(owner, repo, item, release),
                            [item for item in self.open_threads(owner, repo)
                             if numbers is None or item["number"] in numbers])
        return {"schema": SNAPSHOT_SCHEMA, "repo": f"{owner}/{repo}", "taken_at": iso(now),
                "latest_release": release, "threads": threads}

    def one_thread(self, owner: str, repo: str, number: int, now: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
        """A snapshot of one thread read by its number (no list of every open thread), and the raw issue.

        The thread is kept whether it is open or closed; the caller decides what a closed one means."""
        release = self.latest_release(owner, repo)
        item = self.issue(owner, repo, number)
        snap = {"schema": SNAPSHOT_SCHEMA, "repo": f"{owner}/{repo}", "taken_at": iso(now),
                "latest_release": release, "threads": [self.thread(owner, repo, item, release)]}
        return snap, item

    def write_snapshot(self, snap: Mapping[str, Any], now: datetime) -> Path:
        owner, repo = snap["repo"].split("/", 1)
        folder = self.root / self.policy["github"]["snapshot_dir"] / f"{owner}__{repo}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{now.astimezone(UTC):%Y%m%dT%H%MZ}.json"
        path.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return path


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
