"""Known-issue lookup against OpenMinion's public tracker.

Live mode uses the GitHub REST API (no token needed; GITHUB_TOKEN raises the
limit). Offline mode, and any live failure, falls back to a bundled snapshot so
the agent and the tests work without network access.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx

REPO = "openminion/openminion"
API = "https://api.github.com"
SNAPSHOT_NAME = "openminion_issues.json"

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "error", "errors", "for",
    "from", "has", "have", "i", "in", "into", "is", "it", "its", "my", "no", "not", "of", "on",
    "or", "that", "the", "this", "to", "was", "when", "with", "while", "you", "your",
    "traceback", "most", "recent", "call", "last", "file", "line", "openminion",
}
_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-]{2,}")


@dataclass
class IssueHit:
    number: int
    title: str
    state: str
    url: str
    labels: list[str] = field(default_factory=list)
    updated: str = ""
    score: float = 0.0

    def line(self) -> str:
        labels = f" [{', '.join(self.labels[:4])}]" if self.labels else ""
        return f"#{self.number} ({self.state}) {self.title}{labels} {self.url}"


@dataclass
class IssueDetail:
    number: int
    title: str
    state: str
    url: str
    labels: list[str]
    body: str
    source: str  # "live" or "snapshot"

    def as_text(self, limit: int = 1800) -> str:
        body = self.body.strip()
        if len(body) > limit:
            body = body[:limit].rstrip() + " [...]"
        labels = ", ".join(self.labels) or "none"
        return (
            f"#{self.number} {self.title}\nstate: {self.state}; labels: {labels}; "
            f"source: {self.source}\n{self.url}\n\n{body}"
        )


_ERRORISH = re.compile(
    r"(Error|Exception|Traceback|Warning)\b|\b(error|fails?|failed|failure|refused|denied|missing|"
    r"not found|timed out|invalid|belongs to)\b",
    re.IGNORECASE,
)


def error_lines(body: str, limit: int = 1200) -> str:
    """Lines of an issue that read like error output, for the snapshot.

    The snapshot keeps only the first 600 characters of each body, and reports usually
    quote the error further down. These lines let offline search and the evidence check
    see the quoted error without bundling whole reports.
    """
    kept: list[str] = []
    total = 0
    for raw in body.splitlines():
        line = raw.strip().strip("`").strip()
        if not 12 <= len(line) <= 300 or not _ERRORISH.search(line) or line in kept:
            continue
        if total + len(line) > limit:
            break
        kept.append(line)
        total += len(line) + 1
    return "\n".join(kept)


_TABLE_SEPARATOR = re.compile(r"^\|?[\s:\-|]+\|?$")
_HEADING = re.compile(r"^#{1,6}\s+(.*)$")
# Sections written for maintainers, not for someone looking for a workaround.
_MAINTAINER_SECTIONS = ("cause", "root cause", "suggested fix", "proposed fix", "environment", "fix")
_OUTCOME_CUES = (
    (re.compile(r"\bwork\s?around\b", re.IGNORECASE), 3),
    (re.compile(r"\b(works?|worked|succeeds?|only)\b", re.IGNORECASE), 2),
    (re.compile(r"\b(rc|exit(?: code)?)\s*[=:]?\s*\d\b", re.IGNORECASE), 2),
    (re.compile(r"\b(cannot|can't|does not|doesn't|no longer|instead|recovers?|fixed)\b", re.IGNORECASE), 1),
)


def outcome_lines(body: str, limit: int = 1100, line_limit: int = 300) -> str:
    """Lines of an issue that say what works, what fails, or a workaround.

    OpenMinion 0.1.26 cuts every string in a tool result at 1,200 characters, so a long
    report's results table never reaches the model when the body is sent whole. These lines
    go in their own field: table rows first, then sentences with workaround and result
    words, kept in the report's order.
    """
    candidates: list[tuple[int, int, str]] = []
    section = ""
    for position, raw in enumerate(body.splitlines()):
        line = raw.strip()
        heading = _HEADING.match(line)
        if heading:
            section = heading.group(1).strip().lower()
            continue
        if not line or section in _MAINTAINER_SECTIONS or _TABLE_SEPARATOR.match(line):
            continue
        score = 3 if line.startswith("|") else 0
        score += sum(weight for cue, weight in _OUTCOME_CUES if cue.search(line))
        if score:
            candidates.append((score, position, line[:line_limit]))
    chosen: list[tuple[int, str]] = []
    total = 0
    for score, position, line in sorted(candidates, key=lambda item: (-item[0], item[1])):
        if total + len(line) + 1 > limit:
            continue
        chosen.append((position, line))
        total += len(line) + 1
    return "\n".join(line for _, line in sorted(chosen))


def keywords(text: str, limit: int = 8) -> list[str]:
    """Pull search terms out of an error message: identifiers and rare words first."""
    seen: list[str] = []
    for token in _TOKEN.findall(text):
        cleaned = token.strip(".-_").lower()
        if len(cleaned) < 3 or cleaned in _STOPWORDS or cleaned.isdigit():
            continue
        if cleaned not in seen:
            seen.append(cleaned)
    # Identifiers with underscores, dots or CamelCase are the most specific.
    seen.sort(key=lambda word: (not any(ch in word for ch in "_."), -len(word)))
    return seen[:limit]


class IssueIndex:
    """Ranks snapshot issues by keyword overlap (a small TF-IDF)."""

    def __init__(self, issues: list[dict]):
        self.issues = issues
        self._docs = [self._tokens(issue) for issue in issues]
        total = max(1, len(self._docs))
        frequency: dict[str, int] = {}
        for doc in self._docs:
            for term in set(doc):
                frequency[term] = frequency.get(term, 0) + 1
        self._idf = {term: math.log(1 + total / count) for term, count in frequency.items()}

    @staticmethod
    def _tokens(issue: dict) -> list[str]:
        text = (
            f"{issue.get('title', '')} {issue.get('title', '')} {issue.get('body', '')} "
            f"{issue.get('error_lines', '')}"
        )
        return [token.strip(".-_").lower() for token in _TOKEN.findall(text)]

    def search(self, query: str, limit: int = 5) -> list[IssueHit]:
        terms = keywords(query, limit=12)
        scored: list[tuple[float, dict]] = []
        for issue, doc in zip(self.issues, self._docs):
            if not doc:
                continue
            counts: dict[str, int] = {}
            for token in doc:
                counts[token] = counts.get(token, 0) + 1
            score = sum(self._idf.get(term, 0.0) * math.log(1 + counts.get(term, 0)) for term in terms)
            if score > 0:
                scored.append((score, issue))
        scored.sort(key=lambda pair: (-pair[0], -int(pair[1].get("number", 0))))
        return [_hit_from_issue(issue, score) for score, issue in scored[:limit]]

    def get(self, number: int) -> dict | None:
        for issue in self.issues:
            if int(issue.get("number", -1)) == number:
                return issue
        return None


def _hit_from_issue(issue: dict, score: float = 0.0) -> IssueHit:
    return IssueHit(
        number=int(issue.get("number", 0)),
        title=str(issue.get("title", "")),
        state=str(issue.get("state", "")),
        url=str(issue.get("url") or issue.get("html_url") or ""),
        labels=[str(label) for label in issue.get("labels", [])],
        updated=str(issue.get("updated", "")),
        score=round(score, 3),
    )


def load_snapshot(data_dir: Path) -> IssueIndex:
    path = data_dir / SNAPSHOT_NAME
    if not path.is_file():
        return IssueIndex([])
    payload = json.loads(path.read_text(encoding="utf-8"))
    return IssueIndex(payload.get("issues", []))


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _label_names(raw: list) -> list[str]:
    return [str(item.get("name", "")) for item in raw or [] if isinstance(item, dict) and item.get("name")]


class IssueSource:
    """Live GitHub search with a snapshot fallback. `mode` is 'live' or 'offline'."""

    def __init__(self, client: httpx.Client, data_dir: Path, mode: str = "live"):
        self.client = client
        self.mode = mode
        self.snapshot = load_snapshot(data_dir)
        self.last_source = "snapshot" if mode == "offline" else "live"
        self.notes: list[str] = []
        # Search results carry each issue's full body, so reading a candidate needs no
        # second request. Unauthenticated, GitHub allows only 60 of those an hour.
        self._from_search: dict[int, IssueDetail] = {}

    def search(self, query: str, limit: int = 5) -> list[IssueHit]:
        if self.mode == "live":
            try:
                hits = self._search_live(query, limit)
                self.last_source = "live"
                if hits:
                    return hits
            except httpx.HTTPError as exc:
                self.notes.append(f"live search failed ({type(exc).__name__}); used the snapshot")
        self.last_source = "snapshot"
        return self.snapshot.search(query, limit)

    def get(self, number: int) -> IssueDetail | None:
        if self.mode == "live" and number in self._from_search:
            self.last_source = "live"
            return self._from_search[number]
        if self.mode == "live":
            try:
                response = self.client.get(f"{API}/repos/{REPO}/issues/{number}", headers=_headers())
                if response.status_code == 404:
                    return None
                response.raise_for_status()
                item = response.json()
                self.last_source = "live"
                return IssueDetail(
                    number=int(item["number"]),
                    title=str(item.get("title", "")),
                    state=str(item.get("state", "")),
                    url=str(item.get("html_url", "")),
                    labels=_label_names(item.get("labels", [])),
                    body=str(item.get("body") or ""),
                    source="live",
                )
            except httpx.HTTPError as exc:
                self.notes.append(f"live issue read failed ({type(exc).__name__}); used the snapshot")
        issue = self.snapshot.get(number)
        if issue is None:
            return None
        self.last_source = "snapshot"
        body = str(issue.get("body", ""))
        # Headings, so the line pickers treat each as its own section of the report.
        if issue.get("error_lines"):
            body += f"\n\n## Error lines from the full report\n\n{issue['error_lines']}"
        if issue.get("outcome_lines"):
            body += f"\n\n## What works or fails, from the full report\n\n{issue['outcome_lines']}"
        return IssueDetail(
            number=int(issue["number"]),
            title=str(issue.get("title", "")),
            state=str(issue.get("state", "")),
            url=str(issue.get("url", "")),
            labels=[str(label) for label in issue.get("labels", [])],
            body=body,
            source="snapshot",
        )

    def _search_live(self, query: str, limit: int) -> list[IssueHit]:
        terms = keywords(query, limit=6)
        if not terms:
            return []
        hits: list[IssueHit] = []
        # GitHub search ANDs terms, so widen step by step until something matches.
        for width in (len(terms), 3, 2, 1):
            q = " ".join(terms[:width]) + f" repo:{REPO} is:issue"
            response = self.client.get(
                f"{API}/search/issues",
                params={"q": q, "per_page": limit},  # GitHub's default order is best match
                headers=_headers(),
            )
            response.raise_for_status()
            items = response.json().get("items", [])
            hits = [
                IssueHit(
                    number=int(item["number"]),
                    title=str(item.get("title", "")),
                    state=str(item.get("state", "")),
                    url=str(item.get("html_url", "")),
                    labels=_label_names(item.get("labels", [])),
                    updated=str(item.get("updated_at", "")),
                )
                for item in items
            ]
            for item in items:
                if isinstance(item.get("body"), str):
                    self._from_search[int(item["number"])] = IssueDetail(
                        number=int(item["number"]),
                        title=str(item.get("title", "")),
                        state=str(item.get("state", "")),
                        url=str(item.get("html_url", "")),
                        labels=_label_names(item.get("labels", [])),
                        body=item["body"],
                        source="live",
                    )
            if hits or width == 1:
                break
        return hits[:limit]


def hits_as_text(hits: list[IssueHit], source: str) -> str:
    if not hits:
        return f"No matching OpenMinion issues found ({source})."
    lines = [f"Closest OpenMinion issues ({source}):"]
    lines += [f"- {hit.line()}" for hit in hits]
    return "\n".join(lines)


def to_jsonable(hits: list[IssueHit]) -> list[dict]:
    return [asdict(hit) for hit in hits]
