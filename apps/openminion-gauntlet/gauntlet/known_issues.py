"""Local index of OpenMinion GitHub issues for duplicate detection.

`gauntlet issues sync` downloads public issues once into data/known_issues.json.
Search is a small BM25 ranking over titles and bodies, so it runs offline.
"""

from __future__ import annotations

import json
import math
import os
import re
import urllib.request
from collections import Counter
from functools import lru_cache

from .targets import ROOT

CACHE = ROOT / "data" / "known_issues.json"
REPO = "openminion/openminion"
_WORD = re.compile(r"[a-z0-9_]+")
_STOP = set(
    "the a an and or of to in on for is are be it this that with as at by from not no "
    "when then than but if into via was were has have had does do can should would".split()
)


def sync(max_pages: int = 30) -> int:
    issues: list[dict] = []
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "gauntlet-issue-sync"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for page in range(1, max_pages + 1):
        url = f"https://api.github.com/repos/{REPO}/issues?state=all&per_page=100&page={page}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            batch = json.load(resp)
        if not batch:
            break
        for item in batch:
            if "pull_request" in item:
                continue
            issues.append(
                {
                    "number": item["number"],
                    "title": item["title"],
                    "state": item["state"],
                    "labels": [l["name"] for l in item.get("labels", [])],
                    "body": (item.get("body") or "")[:4000],
                    "url": item["html_url"],
                }
            )
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(issues, indent=0))
    _index.cache_clear()
    return len(issues)


def _tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


@lru_cache(maxsize=1)
def _index():
    if not CACHE.exists():
        return [], [], {}, 0.0
    issues = json.loads(CACHE.read_text())
    docs = [_tokens(f"{i['title']} {i['title']} {i['body']}") for i in issues]
    df: Counter = Counter()
    for doc in docs:
        df.update(set(doc))
    avg = sum(len(d) for d in docs) / max(len(docs), 1)
    return issues, docs, df, avg


def count() -> int:
    return len(_index()[0])


def get(number: int) -> dict | None:
    for issue in _index()[0]:
        if issue["number"] == number:
            return issue
    return None


def search(query: str, limit: int = 5) -> list[dict]:
    issues, docs, df, avg = _index()
    terms = _tokens(query)
    if not issues or not terms:
        return []
    n = len(docs)
    scored = []
    for issue, doc in zip(issues, docs):
        tf = Counter(doc)
        score = 0.0
        for term in terms:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            freq = tf[term]
            score += idf * freq * 2.2 / (freq + 1.2 * (0.25 + 0.75 * len(doc) / avg))
        if score > 0:
            scored.append((score, issue))
    scored.sort(key=lambda x: -x[0])
    return [
        {
            "number": i["number"],
            "title": i["title"],
            "state": i["state"],
            "url": i["url"],
            "score": round(s, 2),
            "excerpt": i["body"][:400],
        }
        for s, i in scored[:limit]
    ]


def slim_issues() -> list[dict]:
    """Number, title, state, labels and a short excerpt for the dashboard's issue explorer."""
    import json as _json
    out = []
    for item in _index()[0]:
        labels = item.get("labels") or []
        if isinstance(labels, str):
            try:
                labels = _json.loads(labels)
            except Exception:
                labels = []
        body = " ".join(str(item.get("body") or "").split())
        out.append({"number": int(item["number"]), "title": item.get("title", ""), "state": item.get("state", ""),
                    "labels": labels, "excerpt": body[:220], "url": item.get("url", "")})
    return out
