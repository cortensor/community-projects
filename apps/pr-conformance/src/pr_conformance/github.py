"""Small read-only GitHub REST client built on the standard library."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
MAX_FILE_BYTES = 200_000


class GitHubError(RuntimeError):
    """Raised when GitHub answers with an error status."""


def _get(url: str) -> bytes:
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "pr-conformance")
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        hint = ""
        if exc.code == 403:
            hint = " (rate limited: set GITHUB_TOKEN to raise the limit)"
        raise GitHubError(f"GitHub {exc.code} for {url}{hint}") from exc


def _json(url: str):
    return json.loads(_get(url).decode("utf-8"))


def list_open_pulls(repo: str, limit: int = 10) -> list[dict]:
    """Open pull requests, newest first, trimmed to the fields the review needs."""
    data = _json(f"{API}/repos/{repo}/pulls?state=open&per_page={max(1, min(limit, 100))}")
    return [
        {
            "number": pr["number"],
            "title": pr["title"],
            "author": pr["user"]["login"],
            "created_at": pr["created_at"],
            "url": pr["html_url"],
            "changed_files": pr.get("changed_files"),
        }
        for pr in data
    ]


def pull_meta(repo: str, number: int) -> dict:
    pr = _json(f"{API}/repos/{repo}/pulls/{number}")
    return {
        "number": pr["number"],
        "title": pr["title"],
        "author": pr["user"]["login"],
        "body": pr.get("body") or "",
        "head_sha": pr["head"]["sha"],
        "head_repo": pr["head"]["repo"]["full_name"] if pr["head"].get("repo") else None,
        "changed_files": pr.get("changed_files", 0),
        "url": pr["html_url"],
    }


def pull_file_names(repo: str, number: int) -> list[str]:
    names: list[str] = []
    page = 1
    while True:
        chunk = _json(f"{API}/repos/{repo}/pulls/{number}/files?per_page=100&page={page}")
        if not chunk:
            return names
        names.extend(item["filename"] for item in chunk)
        if len(chunk) < 100:
            return names
        page += 1


def raw_text(full_repo: str, path: str, ref: str) -> str:
    """Fetch one file at a ref, or an empty string when it is missing."""
    try:
        blob = _get(f"{RAW}/{full_repo}/{ref}/{path}")
    except GitHubError:
        return ""
    if len(blob) > MAX_FILE_BYTES:
        return ""
    try:
        return blob.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def snapshot(repo: str, number: int) -> dict:
    """Collect the names and key file bodies for one pull request."""
    meta = pull_meta(repo, number)
    names = pull_file_names(repo, number)
    from pr_conformance.checklist import detect_app_dir

    app_dir = detect_app_dir(names)
    wanted = {"README.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md",
              "pyproject.toml", "PROJECTS.yml", "LICENSE", "requirements.txt"}
    files: dict[str, str] = {}
    for name in names:
        base = name.rsplit("/", 1)[-1]
        if base in wanted or name.endswith(".py"):
            text = raw_text(meta["head_repo"] or repo, name, meta["head_sha"])
            if text:
                files[name] = text
    return {"meta": meta, "names": names, "files": files, "app_dir": app_dir}
