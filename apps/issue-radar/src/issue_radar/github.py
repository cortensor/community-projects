"""GitHub reads with an on-disk cache.

Only public, read-only endpoints are used. A token is optional: when
``GITHUB_TOKEN`` is set (or ``gh auth token`` works) the higher rate limit is
used, otherwise the anonymous limit applies. Nothing here writes to GitHub.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable

from .models import IssueSnapshot, utc_now

API = "https://api.github.com"
USER_AGENT = "issue-radar/1.0 (+https://github.com/hhddyhiid)"


class GitHubError(RuntimeError):
    pass


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    try:
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=8
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


class GitHubClient:
    def __init__(self, cache_dir: Path, *, cache_ttl_seconds: int = 6 * 3600) -> None:
        self.cache_dir = cache_dir
        self.cache_ttl_seconds = cache_ttl_seconds
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # -- low level -----------------------------------------------------
    def _cache_path(self, name: str) -> Path:
        return self.cache_dir / f"{name}.json"

    def _cached(self, name: str) -> Any | None:
        path = self._cache_path(name)
        if not path.exists():
            return None
        if time.time() - path.stat().st_mtime > self.cache_ttl_seconds:
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _request(url: str, headers: dict[str, str]) -> Any:
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise GitHubError(f"GitHub {exc.code} for {url}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise GitHubError(f"GitHub unreachable: {exc.reason}") from exc

    def _store(self, name: str, payload: Any) -> None:
        path = self._cache_path(name)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _get(self, path: str, *, params: str = "", cache_name: str) -> Any:
        cached = self._cached(cache_name)
        if cached is not None:
            return cached
        url = f"{API}{path}"
        if params:
            url = f"{url}?{params}"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
        token = _token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            payload = self._request(url, headers)
        except GitHubError as exc:
            # A stale GH_TOKEN must not make public reads fail: retry anonymously.
            if "GitHub 401" in str(exc) and token:
                headers.pop("Authorization", None)
                payload = self._request(url, headers)
            else:
                raise
        self._store(cache_name, payload)
        return payload

    # -- public --------------------------------------------------------
    def open_issues(self, repo: str, *, limit: int = 30) -> list[IssueSnapshot]:
        """Open issues, newest activity first, pull requests removed."""

        slug = repo.replace("/", "-")
        raw = self._get(
            f"/repos/{repo}/issues",
            params=f"state=open&sort=updated&direction=desc&per_page={max(1, min(limit * 2, 100))}",
            cache_name=f"{slug}-issues",
        )
        issues: list[IssueSnapshot] = []
        for item in raw:
            if "pull_request" in item:
                continue
            issues.append(
                IssueSnapshot(
                    repo=repo,
                    number=item["number"],
                    title=item.get("title", ""),
                    body=(item.get("body") or "")[:8000],
                    url=item.get("html_url", ""),
                    state=item.get("state", "open"),
                    labels=[label["name"] for label in item.get("labels", [])],
                    comments=item.get("comments", 0),
                    author=(item.get("user") or {}).get("login", ""),
                    created_at=item.get("created_at", ""),
                    updated_at=item.get("updated_at", ""),
                )
            )
            if len(issues) >= limit:
                break
        return issues

    def issue(self, repo: str, number: int) -> IssueSnapshot:
        slug = repo.replace("/", "-")
        item = self._get(
            f"/repos/{repo}/issues/{number}", cache_name=f"{slug}-issue-{number}"
        )
        return IssueSnapshot(
            repo=repo,
            number=item["number"],
            title=item.get("title", ""),
            body=(item.get("body") or "")[:12000],
            url=item.get("html_url", ""),
            state=item.get("state", "open"),
            labels=[label["name"] for label in item.get("labels", [])],
            comments=item.get("comments", 0),
            author=(item.get("user") or {}).get("login", ""),
            created_at=item.get("created_at", ""),
            updated_at=item.get("updated_at", ""),
        )

    def merged_pulls(self, repo: str, *, limit: int = 12) -> list[dict[str, Any]]:
        slug = repo.replace("/", "-")
        raw = self._get(
            f"/repos/{repo}/pulls",
            params=f"state=closed&sort=updated&direction=desc&per_page=40",
            cache_name=f"{slug}-pulls",
        )
        merged = [item for item in raw if item.get("merged_at")]
        return merged[:limit]

    def recent_releases(self, repo: str, *, limit: int = 3) -> list[dict[str, Any]]:
        slug = repo.replace("/", "-")
        raw = self._get(
            f"/repos/{repo}/releases",
            params=f"per_page={limit}",
            cache_name=f"{slug}-releases",
        )
        return raw


def load_snapshot(path: Path) -> tuple[list[IssueSnapshot], list[dict[str, Any]]]:
    """Load a bundled example snapshot (issues + pulls)."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    issues = [IssueSnapshot.model_validate(item) for item in payload.get("issues", [])]
    pulls: Iterable[dict[str, Any]] = payload.get("pulls", [])
    return issues, list(pulls)


def snapshot_from_api(
    client: GitHubClient, repo: str, *, issues: int = 12, pulls: int = 8
) -> dict[str, Any]:
    return {
        "repo": repo,
        "captured_at": utc_now(),
        "issues": [item.model_dump() for item in client.open_issues(repo, limit=issues)],
        "pulls": client.merged_pulls(repo, limit=pulls),
    }
