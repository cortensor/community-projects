"""GitHub issue fetching with the standard library only (no extra dependencies)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

API_ROOT = "https://api.github.com"
USER_AGENT = "minion-triage/0.1 (OpenMinion hackathon project)"
BODY_EXCERPT_CHARS = 240


class GitHubError(RuntimeError):
    """Raised when the GitHub API cannot return the requested issues."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _request(url: str) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # pragma: no cover - network path
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise GitHubError(f"GitHub API returned {exc.code}: {detail}", status=exc.code) from exc
    except urllib.error.URLError as exc:  # pragma: no cover - network path
        raise GitHubError(f"GitHub API unreachable: {exc.reason}") from exc


def compact_issue(raw: dict[str, Any]) -> dict[str, Any]:
    """Reduce one GitHub issue payload to the fields a triager actually needs."""

    body = " ".join(str(raw.get("body") or "").split())
    if len(body) > BODY_EXCERPT_CHARS:
        body = body[:BODY_EXCERPT_CHARS] + " ..."
    labels = [str(label.get("name", "")) for label in raw.get("labels") or []]
    return {
        "number": int(raw.get("number", 0)),
        "title": str(raw.get("title") or ""),
        "author": str((raw.get("user") or {}).get("login") or ""),
        "created": str(raw.get("created_at") or "")[:10],
        "comments": int(raw.get("comments") or 0),
        "labels": labels,
        "body": body,
    }


def list_open_issues(
    repo: str,
    *,
    limit: int = 6,
    skip: set[int] | None = None,
    scan: int = 30,
) -> list[dict[str, Any]]:
    """Return up to ``limit`` open issues, newest first, skipping ``skip`` numbers.

    Pull requests are excluded because the GitHub issues endpoint interleaves them.
    """

    skip = skip or set()
    collected: list[dict[str, Any]] = []
    page = 1
    while len(collected) < limit and page <= 4:
        payload = _request(
            f"{API_ROOT}/repos/{repo}/issues"
            f"?state=open&sort=created&direction=desc&per_page={min(scan, 100)}&page={page}"
        )
        if not isinstance(payload, list) or not payload:
            break
        for raw in payload:
            if "pull_request" in raw:
                continue
            number = int(raw.get("number", 0))
            if number in skip:
                continue
            collected.append(compact_issue(raw))
            if len(collected) >= limit:
                break
        if len(payload) < scan:
            break
        page += 1
    return collected


def fetch_issue(repo: str, number: int) -> dict[str, Any]:
    """Return one issue, with the untruncated body, for follow-up drafting."""

    raw = _request(f"{API_ROOT}/repos/{repo}/issues/{number}")
    issue = compact_issue(raw)
    issue["body"] = " ".join(str(raw.get("body") or "").split())
    return issue


def add_labels(repo: str, number: int, labels: list[str], *, dry_run: bool = True) -> dict[str, Any]:
    """Add labels to an issue. Dry run by default; a real call needs GITHUB_TOKEN."""

    if dry_run:
        return {"dry_run": True, "repo": repo, "number": number, "labels": labels}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise GitHubError("GITHUB_TOKEN is required for a real label change")
    request = urllib.request.Request(
        f"{API_ROOT}/repos/{repo}/issues/{number}/labels",
        data=json.dumps({"labels": labels}).encode("utf-8"),
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # pragma: no cover - network path
        raise GitHubError(f"label update failed with {exc.code}", status=exc.code) from exc
