"""Ingest real GitHub issue URLs via GitHub REST API or local bug report JSON fixtures."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any

import httpx

from .models import IssuePayload

_GITHUB_ISSUE_URL_RE = re.compile(
    r"^https?://github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+)/issues/(?P<number>\d+)(?:[/?#].*)?$"
)
_FILE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.(?:py|ts|tsx|js|jsx|json|toml|yaml|yml|md|rs|go))"
)
_SYMBOL_RE = re.compile(
    r"`([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?)\s*(?:\([^)]*\))?`"
)


def is_github_issue_url(value: str) -> bool:
    return bool(_GITHUB_ISSUE_URL_RE.match(value.strip()))


def parse_github_issue_url(url: str) -> tuple[str, str, int]:
    match = _GITHUB_ISSUE_URL_RE.match(url.strip())
    if not match:
        raise ValueError(
            f"Unsupported GitHub issue URL {url!r}. "
            "Expected https://github.com/<owner>/<repo>/issues/<number>"
        )
    return match.group("owner"), match.group("repo"), int(match.group("number"))


def extract_candidate_files(text: str) -> list[str]:
    """Extract unique repo-relative candidate file paths mentioned in issue text."""
    seen: list[str] = []
    for match in _FILE_PATH_RE.finditer(text or ""):
        candidate = match.group(1).lstrip("./")
        if candidate.startswith("http") or candidate.startswith("github.com/"):
            continue
        if candidate not in seen:
            seen.append(candidate)
    return seen


def extract_candidate_symbols(text: str) -> list[str]:
    """Extract unique code-formatted symbols (functions, methods, classes) from issue text."""
    seen: list[str] = []
    skip_exact = {"true", "false", "none", "null", "int", "str", "dict", "list"}
    for match in _SYMBOL_RE.finditer(text or ""):
        raw = match.group(1).strip()
        if not raw or raw.lower() in skip_exact:
            continue
        if "/" in raw or "." in raw and raw.split(".")[-1] in {"py", "ts", "js", "json"}:
            continue
        if raw not in seen:
            seen.append(raw)
    return seen


def load_issue_from_file(path: str | Path) -> IssuePayload:
    file_path = Path(path).expanduser().resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"Issue fixture file not found: {file_path}")
    raw = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Issue fixture must be a JSON object: {file_path}")
    return _normalize_issue_dict(raw, default_source="local-fixture")


def fetch_github_issue(
    url: str,
    *,
    token: str | None = None,
    timeout_seconds: float = 20.0,
) -> IssuePayload:
    owner, repo, number = parse_github_issue_url(url)
    api_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{number}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MinionTriage/0.1.0 (OpenMinion 0.1)",
    }
    resolved_token = (token or os.environ.get("GITHUB_TOKEN", "")).strip()
    if resolved_token:
        headers["Authorization"] = f"Bearer {resolved_token}"
    with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
        response = client.get(api_url, headers=headers)
        response.raise_for_status()
        data = response.json()
    labels = [
        str(item.get("name", ""))
        for item in data.get("labels", [])
        if isinstance(item, dict) and item.get("name")
    ]
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    normalized = {
        "source": "github-api",
        "repo": f"{owner}/{repo}",
        "number": int(data.get("number", number)),
        "title": str(data.get("title", "")).strip(),
        "body": str(data.get("body") or ""),
        "author": str(user.get("login", "unknown")),
        "state": str(data.get("state", "open")),
        "labels": labels,
        "url": str(data.get("html_url") or url),
    }
    return _normalize_issue_dict(normalized, default_source="github-api")


def ingest_issue(source: str, *, github_token: str | None = None) -> IssuePayload:
    """Ingest either a live GitHub issue URL or a local bug report JSON path."""
    cleaned = source.strip()
    if is_github_issue_url(cleaned):
        return fetch_github_issue(cleaned, token=github_token)
    return load_issue_from_file(cleaned)


def _normalize_issue_dict(raw: dict[str, Any], *, default_source: str) -> IssuePayload:
    title = str(raw.get("title", "")).strip()
    body = str(raw.get("body", "") or "")
    combined = f"{title}\n{body}"
    candidate_files = raw.get("candidate_files") or extract_candidate_files(combined)
    candidate_symbols = raw.get("candidate_symbols") or extract_candidate_symbols(combined)
    return IssuePayload(
        source=str(raw.get("source") or default_source),
        repo=str(raw.get("repo") or "local/unknown-repo"),
        number=int(raw.get("number") or 0),
        title=title,
        body=body,
        author=str(raw.get("author") or "unknown"),
        state=str(raw.get("state") or "open"),
        labels=[str(lbl) for lbl in (raw.get("labels") or [])],
        url=str(raw.get("url") or ""),
        candidate_files=[str(item) for item in candidate_files],
        candidate_symbols=[str(item) for item in candidate_symbols],
    )
