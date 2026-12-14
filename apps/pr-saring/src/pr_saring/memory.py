"""Local memory for PR Saring: past reviews in one JSON file.

The agent recalls past verdicts for the same PR (and the same repo) so a
re-run can say "previously reviewed as X" instead of starting from zero.
This is the project's own explicit memory, separate from OpenMinion's
built-in session memory, so it stays auditable in plain JSON.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

DEFAULT_PATH = "memory.json"


def load(path: str = DEFAULT_PATH) -> dict:
    """Load the memory file; empty memory when the file is missing."""
    if not os.path.exists(path):
        return {"reviews": []}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    data.setdefault("reviews", [])
    return data


def save(data: dict, path: str = DEFAULT_PATH) -> None:
    """Write the memory file (creates parent dirs as needed)."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def recall(data: dict, repo: str, number: int) -> list[dict]:
    """Past reviews for one exact PR, newest first."""
    out = [
        r for r in data.get("reviews", [])
        if r.get("repo") == repo and r.get("number") == number
    ]
    return sorted(out, key=lambda r: r.get("reviewed_at", ""), reverse=True)


def recall_repo(data: dict, repo: str, limit: int = 5) -> list[dict]:
    """Most recent past reviews for the repo (any PR), newest first."""
    out = [r for r in data.get("reviews", []) if r.get("repo") == repo]
    return sorted(out, key=lambda r: r.get("reviewed_at", ""), reverse=True)[:limit]


def record(
    data: dict,
    *,
    repo: str,
    number: int,
    title: str,
    verdict: str,
    findings_count: int,
    model: str,
    run_dir: str,
) -> dict:
    """Append one review record and return it."""
    entry = {
        "repo": repo,
        "number": number,
        "title": title,
        "verdict": verdict,
        "findings_count": findings_count,
        "model": model,
        "run_dir": run_dir,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }
    data.setdefault("reviews", []).append(entry)
    return entry
