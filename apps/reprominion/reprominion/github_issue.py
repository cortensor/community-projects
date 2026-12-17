"""GitHub issue reference parsing and read-only REST fetching."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .models import IssueRef

GITHUB_API = "https://api.github.com"
_URL_RE = re.compile(
    r"^https?://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/issues/(?P<num>\d+)/?(?:[?#].*)?$"
)
_SHORT_RE = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#(?P<num>\d+)$")
_HASH_RE = re.compile(r"^#?(?P<num>\d+)$")
DEFAULT_REPO = "openminion/openminion"
MAX_BODY_CHARS = 12_000


class IssueFetchError(RuntimeError):
    """Raised when the GitHub issue cannot be fetched or is not an issue."""


def parse_issue_ref(text: str, default_repo: str = DEFAULT_REPO) -> IssueRef:
    """Accept a full issue URL, ``owner/repo#123``, ``#123`` or ``123``."""

    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty issue reference")
    url_match = _URL_RE.match(raw)
    if url_match:
        repo = url_match.group("repo")
        number = int(url_match.group("num"))
        return IssueRef(repo=repo, number=number, url=raw)
    short = _SHORT_RE.match(raw)
    if short:
        repo = short.group("repo")
        number = int(short.group("num"))
        return IssueRef(
            repo=repo,
            number=number,
            url=f"https://github.com/{repo}/issues/{number}",
        )
    number_match = _HASH_RE.match(raw)
    if number_match:
        repo = default_repo
        number = int(number_match.group("num"))
        return IssueRef(
            repo=repo,
            number=number,
            url=f"https://github.com/{repo}/issues/{number}",
        )
    raise ValueError(
        f"unrecognized issue reference {text!r}; expected a GitHub issue URL, "
        "owner/repo#123, #123 or 123"
    )


def normalize_issue(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep the fields ReproMinion needs from a GitHub issue payload."""

    if "pull_request" in payload:
        raise IssueFetchError(
            f"#{payload.get('number')} is a pull request, not an issue"
        )
    body = str(payload.get("body") or "")
    full_body = body
    labels = [
        str(label.get("name"))
        for label in payload.get("labels") or []
        if isinstance(label, dict) and label.get("name")
    ]
    user = payload.get("user") or {}
    return {
        "repo": _repo_from_url(payload.get("repository_url") or ""),
        "number": int(payload.get("number") or 0),
        "title": str(payload.get("title") or ""),
        "state": str(payload.get("state") or ""),
        "url": str(payload.get("html_url") or ""),
        "author": str(user.get("login") or ""),
        "labels": labels,
        "created_at": str(payload.get("created_at") or ""),
        "body": full_body,
        "body_truncated": len(full_body) > MAX_BODY_CHARS,
    }


def _repo_from_url(repository_url: str) -> str:
    marker = "/repos/"
    if marker in repository_url:
        return repository_url.split(marker, 1)[1]
    return ""


def fetch_issue(
    repo: str,
    number: int,
    *,
    token: str | None = None,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Fetch one issue through the public GitHub REST API (read-only)."""

    url = f"{GITHUB_API}/repos/{repo}/issues/{number}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "reprominion/0.1",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = token or os.environ.get("GITHUB_TOKEN") or ""
    if token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:  # noqa: BLE001 - best-effort error detail
            detail = ""
        raise IssueFetchError(
            f"GitHub API returned HTTP {exc.code} for {repo}#{number}: {detail}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise IssueFetchError(f"could not fetch {repo}#{number}: {exc}") from exc
    issue = normalize_issue(payload)
    if not issue["repo"]:
        issue["repo"] = repo
    if not issue["url"]:
        issue["url"] = f"https://github.com/{repo}/issues/{number}"
    return issue


def cache_issue(issue: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(issue, indent=2, ensure_ascii=False), encoding="utf-8")


def load_cached_issue(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and data.get("title") else None


def issue_for_prompt(issue: dict[str, Any], limit: int = MAX_BODY_CHARS) -> str:
    """Compact text block with the issue content for a model prompt."""

    body = str(issue.get("body") or "")
    truncated = len(body) > limit
    if truncated:
        body = body[:limit] + "\n...[issue body truncated]..."
    labels = ", ".join(issue.get("labels") or []) or "none"
    return (
        f"Issue: {issue.get('repo')}#{issue.get('number')} - {issue.get('title')}\n"
        f"State: {issue.get('state')} | Labels: {labels}\n"
        f"URL: {issue.get('url')}\n\n"
        f"{body}"
    )
