"""Read-only GitHub access for one repository (REST, optional token, on-disk cache)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any

from .models import Comment, Thread

REPO = os.environ.get("TALLYMAN_REPO", "openminion/openminion")
API = "https://api.github.com"
MAINTAINERS = tuple(x for x in os.environ.get("TALLYMAN_MAINTAINERS", "wireindevice").split(",") if x)


class GitHubError(RuntimeError):
    pass


def _token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok
    if shutil.which("gh"):
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return None


_TOKEN: str | None | bool = False


def _auth_header() -> dict[str, str]:
    global _TOKEN
    if _TOKEN is False:
        _TOKEN = _token()
    return {"Authorization": f"Bearer {_TOKEN}"} if _TOKEN else {}


def get(path: str, *, params: dict[str, Any] | None = None, method: str = "GET",
        body: dict | None = None) -> Any:
    url = path if path.startswith("http") else f"{API}{path}"
    if params:
        url += ("&" if "?" in url else "?") + "&".join(f"{k}={v}" for k, v in params.items())
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "tallyman", **_auth_header()}
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code == 403 and "rate limit" in detail.lower():
                raise GitHubError(
                    "GitHub rate limit reached. Set GITHUB_TOKEN (any read-only token) or reuse the cached "
                    "results/<issue>/thread.json and case.json.") from e
            if e.code >= 500 and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise GitHubError(f"GitHub {method} {url} -> {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise GitHubError(f"GitHub unreachable: {e}") from e
    raise GitHubError("unreachable")


def _pages(path: str, per_page: int = 100, limit: int = 1000) -> list[dict]:
    out: list[dict] = []
    page = 1
    while len(out) < limit:
        chunk = get(path, params={"per_page": per_page, "page": page})
        if not chunk:
            break
        out.extend(chunk)
        if len(chunk) < per_page:
            break
        page += 1
    return out


def fetch_thread(n: int) -> Thread:
    issue = get(f"/repos/{REPO}/issues/{n}")
    comments = _pages(f"/repos/{REPO}/issues/{n}/comments")
    return Thread(
        number=n,
        title=issue["title"],
        url=issue["html_url"],
        state=issue["state"].upper(),
        labels=[lb["name"] for lb in issue.get("labels", [])],
        body=issue.get("body") or "",
        comments=[Comment(author=(c.get("user") or {}).get("login", "?"), created=c["created_at"], body=c.get("body") or "")
                  for c in comments],
    )


def linked_pr_numbers(n: int) -> list[int]:
    """PRs that reference or are connected to the issue, from its timeline."""
    events = _pages(f"/repos/{REPO}/issues/{n}/timeline")
    found: list[int] = []
    for ev in events:
        src = (ev.get("source") or {}).get("issue") or {}
        if ev.get("event") == "cross-referenced" and src.get("pull_request"):
            repo_url = (src.get("repository") or {}).get("full_name") or REPO
            if repo_url.lower() == REPO.lower() and src["number"] not in found:
                found.append(src["number"])
    return found


def merged_pr(pr: int) -> tuple[int, str] | None:
    d = get(f"/repos/{REPO}/pulls/{pr}")
    if d.get("merged_at") and d.get("merge_commit_sha"):
        return pr, d["merge_commit_sha"]
    return None


def merged_prs(n: int) -> list[tuple[int, str]]:
    out = []
    for pr in linked_pr_numbers(n):
        m = merged_pr(pr)
        if m:
            out.append(m)
    return out


def issues_with_label(label: str, state: str = "open") -> list[int]:
    items = _pages(f"/repos/{REPO}/issues?labels={label}&state={state}")
    return [i["number"] for i in items if "pull_request" not in i]


def pr_diff(pr: int) -> str:
    """Unified diff of one pull request (cached in memory per process)."""
    if pr in _DIFFS:
        return _DIFFS[pr]
    url = f"{API}/repos/{REPO}/pulls/{pr}"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github.diff", "User-Agent": "tallyman",
                                               **_auth_header()})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise GitHubError(f"diff for PR #{pr}: {e.code}") from e
    _DIFFS[pr] = text
    return text


_DIFFS: dict[int, str] = {}


def post_comment(n: int, body: str) -> str:
    d = get(f"/repos/{REPO}/issues/{n}/comments", method="POST", body={"body": body})
    return d["html_url"]
