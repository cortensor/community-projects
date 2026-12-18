"""OpenMinion tools used by MinionTriage.

Two tools, deliberately at opposite ends of the permission spectrum:

- ``fetch_open_issues`` is declared ``min_scope="READ_ONLY"`` and
  ``idempotent=True``, so OpenMinion's default action policy runs it without
  confirmation.
- ``save_triage_report`` keeps the default ``WRITE_SAFE`` classification and
  is *not* idempotent, so the default policy routes it through the turn's
  ``approval_callback`` before anything touches disk.
"""

from __future__ import annotations

import json
import os
import urllib.request

from openminion import tool

GITHUB_API = "https://api.github.com"
_BODY_LIMIT = 400


def _fetch_issues_json(repo: str, limit: int) -> list[dict]:
    """Fetch open issues (not PRs) for ``owner/name`` from the GitHub API."""
    url = f"{GITHUB_API}/repos/{repo}/issues?state=open&per_page={max(1, min(limit, 30))}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "minion-triage/0.1.0",
        },
    )
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    issues: list[dict] = []
    for item in raw:
        if "pull_request" in item:  # the issues endpoint also returns PRs
            continue
        body = (item.get("body") or "").replace("\r", " ").strip()
        issues.append(
            {
                "number": item["number"],
                "title": item["title"],
                "labels": [lbl["name"] for lbl in item.get("labels", [])],
                "comments": item.get("comments", 0),
                "created_at": item.get("created_at", ""),
                "body_excerpt": body[:_BODY_LIMIT],
            }
        )
    return issues


# In-process capture of the most recent fetch per repo. The agent genuinely
# calls the tool, but the workflow consumes the tool's own return value from
# here instead of trusting the model to echo a large JSON document verbatim
# (small models paraphrase or truncate it — see WHAT_WE_LEARNED.md).
LAST_FETCH: dict[str, list[dict]] = {}


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_open_issues(repo: str, limit: int = 5) -> str:
    """Fetch the newest open issues of a GitHub repository as JSON.

    ``repo`` is ``owner/name``. Pull requests are filtered out. Returns a
    JSON array with number, title, labels, comment count and a body excerpt
    for each issue.
    """

    issues = _fetch_issues_json(repo, limit)
    LAST_FETCH[repo] = issues
    return json.dumps(issues, ensure_ascii=False)


@tool()
def save_triage_report(path: str, markdown: str) -> str:
    """Save the rendered triage report markdown to ``path``.

    This is a local write, so OpenMinion asks the approval callback for
    confirmation before it runs.
    """

    with open(path, "w", encoding="utf-8") as fh:
        fh.write(markdown)
    return f"saved {len(markdown)} chars to {path}"
