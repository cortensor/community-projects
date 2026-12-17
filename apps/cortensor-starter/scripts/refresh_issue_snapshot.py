"""Refresh the bundled OpenMinion issue snapshot used by offline mode and tests.

Usage: uv run python scripts/refresh_issue_snapshot.py
Uses GITHUB_TOKEN when set (unauthenticated: 60 requests an hour is plenty).
Keeps only what search and the example agent need: number, title, state, labels,
dates, link, the first 600 characters of the issue body, the lines of the full body
that read like error output (up to 1,200 characters), and the lines that say what
works or fails (up to 800 characters).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from cortensor_starter.issues import error_lines, outcome_lines

REPO = "openminion/openminion"
OUT = Path(__file__).resolve().parents[1] / "src" / "cortensor_starter" / "data" / "openminion_issues.json"
BODY_CHARS = 600


def main() -> int:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "cortensor-starter/0.1"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    by_number: dict[int, dict] = {}
    seen_items: set[int] = set()
    with httpx.Client(timeout=30, headers=headers) as client:
        # GitHub stops page-based listing after 1,000 items (HTTP 422), so read
        # newest-first, then oldest-first until the two halves meet.
        for direction in ("desc", "asc"):
            for page in range(1, 11):
                response = client.get(
                    f"https://api.github.com/repos/{REPO}/issues",
                    params={"state": "all", "per_page": 100, "page": page, "sort": "created", "direction": direction},
                )
                if response.status_code == 422:
                    break
                response.raise_for_status()
                items = response.json()
                if not items:
                    break
                met_other_half = direction == "asc" and any(item["number"] in seen_items for item in items)
                for item in items:
                    if item["number"] in seen_items:
                        continue
                    seen_items.add(item["number"])
                    if "pull_request" in item:
                        continue
                    by_number[item["number"]] = {
                        "number": item["number"],
                        "title": item.get("title", ""),
                        "state": item.get("state", ""),
                        "labels": [label["name"] for label in item.get("labels", []) if label.get("name")],
                        "created": item.get("created_at", ""),
                        "updated": item.get("updated_at", ""),
                        "url": item.get("html_url", ""),
                        "body": (item.get("body") or "")[:BODY_CHARS],
                        "error_lines": error_lines(item.get("body") or ""),
                        "outcome_lines": outcome_lines(item.get("body") or "", limit=800),
                    }
                print(f"{direction} page {page}: {len(items)} items, {len(by_number)} issues so far", file=sys.stderr)
                if met_other_half:
                    break
    issues = sorted(by_number.values(), key=lambda issue: -issue["number"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "repo": REPO,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(issues),
        "note": (
            "Public issue metadata, the first 600 characters of each body, its error-looking "
            "lines and its lines on what works or fails, for offline search and the evidence check."
        ),
        "issues": issues,
    }
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(issues)} issues to {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
