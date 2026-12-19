"""Check one thread: the labels reader's answer for a single issue or pull request (ADR 0034).

The demo site runs this file, unchanged, in the visitor's browser through Pyodide, next to the same `rules`,
`labels`, `open_prs`, `pr_activity`, `decide`, `digest` and `github` files and the same `config/policy.toml`.
It reads public GitHub data without a token (60 requests an hour per address), uses no model, and returns the
digest line the command-line labels sweep would write for that thread when it is read on its own.

In the browser `xhr_opener` replaces `urllib.request.urlopen`: a synchronous XMLHttpRequest that sends only the
`Accept` header, so the browser makes no preflight request and never sends a token.
"""

from __future__ import annotations

import email.message
import json
import urllib.error
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Self

from followthrough import digest, open_prs
from followthrough.config import load, t
from followthrough.decide import decide_all, with_pr_activity
from followthrough.github import GitHub, GitHubError, RateLimited

READER = "labels"
SENT_HEADERS = {"accept"}  # CORS-safelisted only: no preflight, no token
RATE_HEADERS = {"limit": "x-ratelimit-limit", "remaining": "x-ratelimit-remaining", "reset": "x-ratelimit-reset"}


@dataclass
class Unread:
    """The labels reader reads no message: every thread starts without a reading (as sweep.read_with_labels)."""

    number: int
    checked: None = None
    error: str = "not_read"
    source: str = digest.LABELS_READER


@dataclass
class Report:
    outcomes: list[Unread]
    stopped: str | None = None


@dataclass
class Rate:
    """The last rate-limit headers GitHub sent (strings as sent; empty = not seen)."""

    values: dict[str, str] = field(default_factory=dict)

    def note(self, headers: Mapping[str, str]) -> None:
        for key, name in RATE_HEADERS.items():
            if headers.get(name):
                self.values[key] = headers[name]


def browser_policy(policy: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """`policy` with `[github]` keys replaced by `overrides` (config/pages.toml [check.github])."""
    return {**policy, "github": {**policy["github"], **overrides}}


def parse_number(text: str) -> int | None:
    """A thread number typed by a visitor ("1223" or "#1223"), or None."""
    cleaned = str(text).strip().lstrip("#")
    return int(cleaned) if cleaned.isdigit() and 0 < int(cleaned) < 10**9 else None


def check(client: GitHub, repo: str, number: int, now: datetime, policy: Mapping[str, Any], lang: str
          ) -> dict[str, Any]:
    """The labels reader's digest item for one thread, with its line and action in `lang`.

    A closed thread gets no decision: a sweep reads open threads only."""
    owner, name = repo.split("/", 1)
    snapshot, raw = client.one_thread(owner, name, number, now)
    thread = snapshot["threads"][0]
    base = {"repo": repo, "number": number, "kind": "pr" if thread["is_pr"] else "issue",
            "open": raw.get("state") == "open", "status_labels": [
                lab for lab in thread["labels"] if lab.startswith(policy["labels"]["status_prefix"])]}
    if not base["open"]:
        return {**base, "item": None}
    collector = open_prs.collect(client, snapshot, now, policy) if thread["is_pr"] else None
    verdicts = open_prs.unread_verdicts(snapshot, now, policy)
    report = Report([Unread(number)])
    rows = decide_all(snapshot, report, now, policy, verdicts)
    rows, _ = with_pr_activity(client, snapshot, report, rows, now, policy, collector, verdicts)
    built = digest.build(repo, now, "live", READER, rows, waiting_by_action=policy["waiting_by_action"])
    item = built["items"][0]
    facts = [t(f"results.kind_{base['kind']}", lang)]
    facts += [t("results.label_chip", lang, label=label) for label in base["status_labels"]]
    if item["waiting_on"]:
        facts.append(t(f"results.waiting_{item['waiting_on']}", lang))
    return {**base, "item": item, "as_of": built["as_of"], "action": t(f"actions.{item['action']}", lang),
            "line": digest.line(item, lang), "facts": facts}


def xhr_opener(make_xhr: Callable[[], Any], rate: Rate) -> Callable[..., Any]:
    """An `urlopen` stand-in over a synchronous XMLHttpRequest made by `make_xhr()`."""

    def open_(req: Any, timeout: float | None = None) -> Any:
        xhr = make_xhr()
        xhr.open("GET", req.full_url, False)
        for key, value in req.header_items():
            if key.lower() in SENT_HEADERS:
                xhr.setRequestHeader(key, value)
        try:
            xhr.send()
        except Exception as err:  # noqa: BLE001 (Pyodide raises a JsException: offline or blocked)
            raise urllib.error.URLError(str(err)) from None
        if not xhr.status:
            raise urllib.error.URLError("no response")
        headers = email.message.Message()
        for row in str(xhr.getAllResponseHeaders() or "").splitlines():
            key, sep, value = row.partition(":")
            if sep:
                headers[key.strip()] = value.strip()
        rate.note({k.lower(): v for k, v in headers.items()})
        if xhr.status >= 300:
            raise urllib.error.HTTPError(req.full_url, int(xhr.status), str(xhr.statusText), headers, None)
        return _Response(int(xhr.status), headers, str(xhr.responseText or "").encode("utf-8"))

    return open_


class _Response:
    def __init__(self, status: int, headers: email.message.Message, body: bytes) -> None:
        self.status, self.headers, self._body = status, headers, body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def run(repo: str, typed: str, lang: str, make_xhr: Callable[[], Any], now: datetime | None = None) -> str:
    """The page's call: JSON with `ok`, the result or an error code, the requests made and the rate limit seen."""
    rate = Rate()
    number = parse_number(typed)
    if number is None:
        return json.dumps({"ok": False, "error": "invalid", "rate": rate.values})
    policy = browser_policy(load("policy"), load("pages")["check"]["github"])
    client = GitHub(policy, env={}, opener=xhr_opener(make_xhr, rate))
    error = None
    try:
        result = check(client, repo, number, now or datetime.now(UTC), policy, lang)
    except RateLimited:
        error = "rate_limited"
    except GitHubError as err:
        error = {404: "not_found", 410: "not_found", 403: "rate_limited", 429: "rate_limited"}.get(err.status or 0, "http")
    except urllib.error.URLError:
        error = "offline"
    out = {"ok": False, "error": error} if error else {"ok": True, **result}
    return json.dumps({**out, "requests": len(client.requests), "rate": rate.values})
