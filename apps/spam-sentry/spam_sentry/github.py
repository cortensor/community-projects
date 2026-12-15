"""Read-only GitHub REST client (stdlib only). Uses GITHUB_TOKEN if set, for a higher rate limit."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from .signals import Item

API = "https://api.github.com"
_users: dict[str, dict] = {}


def _get(path: str):
    req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "spam-sentry"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _age_days(iso: str) -> float:
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds() / 86400


def user(login: str) -> dict:
    if login not in _users:
        try:
            _users[login] = _get(f"/users/{login}")
        except Exception:
            _users[login] = {}
    return _users[login]


def recent_items(repo: str, n: int = 30, state: str = "all") -> list[Item]:
    """Newest issues and PRs (the issues endpoint returns both)."""
    raw = _get(f"/repos/{repo}/issues?state={state}&sort=created&direction=desc&per_page={min(n, 100)}")
    items = []
    for x in raw[:n]:
        login = (x.get("user") or {}).get("login", "ghost")
        u = user(login) if (x.get("user") or {}).get("type") != "Bot" else {}
        is_pr = "pull_request" in x
        changed = None
        if is_pr:
            try:
                changed = _get(f"/repos/{repo}/pulls/{x['number']}").get("changed_files")
            except Exception:
                pass
        items.append(Item(number=x["number"], kind="pr" if is_pr else "issue", title=x.get("title") or "", body=x.get("body") or "",
                          author=login, author_age_days=_age_days(u["created_at"]) if u.get("created_at") else None,
                          author_public_repos=u.get("public_repos"), changed_files=changed, url=x.get("html_url", "")))
        time.sleep(0.05)
    return items
