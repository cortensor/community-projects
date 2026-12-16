"""Read bug reports and release notes: GitHub issues and changelogs."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from packaging.version import InvalidVersion, Version

ISSUE_URL = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)")
REPO_URL = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/|$)")
MAX_ISSUE_CHARS = 12000


def _get(url: str, *, accept: str = "application/json", timeout: float = 30) -> bytes:
    headers = {"User-Agent": "firstbad", "Accept": accept}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


@dataclass
class Issue:
    url: str
    title: str
    body: str
    state: str = ""
    labels: tuple[str, ...] = ()

    def as_text(self) -> str:
        text = f"{self.title}\n\n{self.body}".strip()
        return text[:MAX_ISSUE_CHARS]


def fetch_issue(url: str) -> Issue:
    match = ISSUE_URL.match(url.strip())
    if not match:
        raise ValueError(f"not a GitHub issue URL: {url}")
    owner, repo, number = match.groups()
    data = json.loads(_get(f"https://api.github.com/repos/{owner}/{repo}/issues/{number}"))
    labels = tuple(label.get("name", "") for label in data.get("labels") or [])
    return Issue(
        url, data.get("title") or "", data.get("body") or "", data.get("state") or "", labels
    )


def list_issues(
    owner: str, repo: str, *, label: str | None = None, state: str = "open", limit: int = 10
) -> list[Issue]:
    query = f"state={state}&per_page={min(100, max(limit * 2, 10))}"
    if label:
        query += f"&labels={urllib.request.quote(label)}"
    data = json.loads(_get(f"https://api.github.com/repos/{owner}/{repo}/issues?{query}"))
    issues = []
    for item in data:
        if "pull_request" in item:
            continue
        labels = tuple(lb.get("name", "") for lb in item.get("labels") or [])
        issues.append(
            Issue(
                item.get("html_url", ""),
                item.get("title") or "",
                item.get("body") or "",
                item.get("state") or "",
                labels,
            )
        )
        if len(issues) >= limit:
            break
    return issues


VERSION_TOKEN = re.compile(r"(?<![\w.])v?(\d+\.\d+(?:\.\d+)*(?:[a-z]+\d*)?)(?![\w])")


def versions_mentioned(text: str, known: list[str]) -> list[str]:
    """Versions from `known` that the text mentions, most recent first."""
    known_set = set(known)
    found = {m.group(1) for m in VERSION_TOKEN.finditer(text)} & known_set
    try:
        return sorted(found, key=Version, reverse=True)
    except InvalidVersion:
        return sorted(found, reverse=True)


# -- changelogs ---------------------------------------------------------------

CHANGELOG_NAMES = (
    "CHANGELOG.md",
    "CHANGES.md",
    "HISTORY.md",
    "CHANGELOG.rst",
    "CHANGES.rst",
    "HISTORY.rst",
    "NEWS.md",
    "docs/changelog.md",
    "docs/changelog.rst",
)


def _raw_url(url: str) -> str | None:
    m = re.match(r"https?://github\.com/([\w.-]+)/([\w.-]+)/blob/([^/]+)/(.+)", url)
    if m:
        owner, repo, ref, path = m.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
    if url.endswith((".md", ".rst", ".txt")):
        return url
    return None


def changelog_candidates(project_urls: dict[str, str]) -> list[str]:
    out = []
    for key, url in project_urls.items():
        if re.search(r"change|history|release|news", key, re.I):
            raw = _raw_url(url)
            if raw:
                out.append(raw)
    for url in project_urls.values():
        m = REPO_URL.match(url)
        if m:
            owner, repo = m.groups()
            out += [
                f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{name}"
                for name in CHANGELOG_NAMES
            ]
            break
    seen, unique = set(), []
    for url in out:
        if url not in seen:
            seen.add(url)
            unique.append(url)
    return unique


def fetch_changelog(project_urls: dict[str, str]) -> tuple[str, str] | None:
    """Return (url, text) of the first changelog found, or None."""
    for url in changelog_candidates(project_urls):
        try:
            return url, _get(url, accept="text/plain").decode("utf-8", "replace")
        except (urllib.error.URLError, OSError):
            continue
    return None


HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
RST_UNDERLINE = re.compile(r"^([=\-~^*+#])\1{2,}\s*$")
DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def sections(text: str) -> list[tuple[str, str]]:
    """Split a changelog into (heading, body) pairs (Markdown or reStructuredText)."""
    lines = text.splitlines()
    marks: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        m = HEADING.match(line)
        if m and len(m.group(1)) <= 3:
            marks.append((i, m.group(2).strip()))
        elif i > 0 and RST_UNDERLINE.match(line) and lines[i - 1].strip():
            marks.append((i - 1, lines[i - 1].strip()))
    out = []
    for k, (start, title) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(lines)
        body_start = start + (
            2 if RST_UNDERLINE.match(lines[min(start + 1, len(lines) - 1)]) else 1
        )
        out.append((title, "\n".join(lines[body_start:end]).strip()))
    return out


def changes_between(
    text: str,
    before: str,
    after: str,
    *,
    before_date: str = "",
    after_date: str = "",
    limit: int = 12000,
) -> str:
    """The changelog text for releases after `before` up to and including `after`.

    Uses version headings when the changelog has them; otherwise dated headings
    between the two releases' upload dates (date part, inclusive of `after`).
    """
    secs = sections(text)
    try:
        lo, hi = Version(before), Version(after)
    except InvalidVersion:
        lo = hi = None
    picked = []
    if lo is not None:
        for title, body in secs:
            for token in VERSION_TOKEN.finditer(title):
                try:
                    v = Version(token.group(1))
                except InvalidVersion:
                    continue
                if lo < v <= hi:
                    picked.append((title, body))
                    break
    if not picked and before_date and after_date:
        b, a = before_date[:10], after_date[:10]
        for title, body in secs:
            m = DATE.search(title)
            if m and b < m.group(1) <= a:
                picked.append((title, body))
    out = "\n\n".join(f"## {t}\n{b}" for t, b in picked)
    return out[:limit]
