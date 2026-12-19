"""Check a frozen result file against GitHub: who acted last on each thread, and when (ADR 0033).

Every row whose action asks someone to act (`config/ops.toml [check_results.actions]`) is compared with the GitHub
record of the thread and of the pull requests the row links (`pr`, `with_prs`). Events read, GET only:

- the thread being opened, its comments
- for a pull request: submitted reviews, inline review comments, commits (committer date)

Maintainer = `author_association` in `[check_results] maintainer_associations`; a commit takes the association its
author has elsewhere in the same thread, otherwise contributor. Logins ending in `ignore_login_suffix` are dropped,
and so is every event after the file's `as_of`. A row matches when all three hold:

- the last event's role is the action's `last_actor`
- the last event's UTC date is the row's date (first of `date_keys` present)
- as_of minus that date is at least the action's policy.toml [windows] value

Output: thread number, kind, action, roles, dates and match only — no login, name, title or quote, on stdout or in
the per-row file (`output`, under the ignored output dir). A thread GitHub no longer serves (`gone_statuses`, e.g.
deleted after `as_of`) is counted as `gone`, not as a match. Exit 1 when a row does not match or a read failed.

    GITHUB_TOKEN=... uv run python scripts/check_results.py [--results docs/results/<file>.json]
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from followthrough import __version__, config
from followthrough.github import GitHub, GitHubError
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ("match", "mismatch", "gone", "error")
Event = tuple[datetime, str, str]  # (when, login, association) — login stays in memory, never in output


def _who(item: Mapping[str, Any]) -> tuple[str, str]:
    return (item.get("user") or {}).get("login") or "", item.get("author_association") or "NONE"


def thread_events(client: Any, owner: str, repo: str, number: int, is_pr: bool) -> list[Event]:
    issue = client.issue(owner, repo, number)
    events: list[Event] = [(parse_ts(issue["created_at"]), *_who(issue))]
    events += [(parse_ts(c["created_at"]), *_who(c)) for c in client.comments(owner, repo, number)]
    if not is_pr:
        return events
    events += [(parse_ts(r["submitted_at"]), *_who(r)) for r in client.reviews(owner, repo, number)
               if r.get("submitted_at")]
    events += [(parse_ts(c["created_at"]), *_who(c)) for c in client.review_comments(owner, repo, number)]
    known = {login: assoc for _, login, assoc in events if login}
    for commit in client.pull_commits(owner, repo, number):
        login = (commit.get("author") or {}).get("login") or ""
        events.append((parse_ts(commit["commit"]["committer"]["date"]), login, known.get(login, "NONE")))
    return events


def linked(row: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    for number in ([row["pr"]] if row.get("pr") else []) + list(row.get("with_prs") or []):
        if isinstance(number, int) and number != row["number"] and number not in out:
            out.append(number)
    return out


def check_row(row: Mapping[str, Any], events: list[Event], as_of: datetime, rule: Mapping[str, Any],
              windows: Mapping[str, Any], cfg: Mapping[str, Any]) -> dict[str, Any]:
    maintainer = set(cfg["maintainer_associations"])
    suffix = cfg["ignore_login_suffix"]
    kept = sorted(e for e in events if e[0] <= as_of and not e[1].endswith(suffix))
    dates = row.get("dates") or {}
    row_date = next((dates[k] for k in rule["date_keys"] if dates.get(k)), None)
    window = int(windows[rule["window"]])
    out: dict[str, Any] = {"number": row["number"], "kind": row.get("kind"), "action": row["action"],
                           "linked_prs": linked(row), "expected_role": rule["last_actor"], "row_date": row_date,
                           "window_days": window, "last_role": None, "last_date": None, "age_days": None}
    if kept:
        when, _, assoc = kept[-1]
        out["last_role"] = "maintainer" if assoc in maintainer else "contributor"
        out["last_date"] = when.date().isoformat()
        out["age_days"] = (as_of.date() - when.date()).days
    out["role_ok"] = out["last_role"] == rule["last_actor"]
    out["date_ok"] = row_date is not None and out["last_date"] == row_date
    out["age_ok"] = out["age_days"] is not None and out["age_days"] >= window
    out["match"] = out["role_ok"] and out["date_ok"] and out["age_ok"]
    return out


def check(results: Mapping[str, Any], client: Any, policy: Mapping[str, Any], ops: Mapping[str, Any]) -> list[dict]:
    cfg = ops["check_results"]
    owner, repo = results["repo"].split("/", 1)
    as_of = parse_ts(results["as_of"])
    rows = []
    for row in results["items"]:
        rule = cfg["actions"].get(row["action"])
        if rule is None:
            continue
        try:
            events = thread_events(client, owner, repo, row["number"], row.get("kind") == "pr")
            for number in linked(row):
                events += thread_events(client, owner, repo, number, True)
        except GitHubError as err:  # message = HTTP status and API path only
            result = "gone" if err.status in cfg["gone_statuses"] else "error"
            rows.append({"number": row["number"], "action": row["action"], "match": False, "result": result,
                         "error": str(err)})
            continue
        checked = check_row(row, events, as_of, rule, policy["windows"], cfg)
        rows.append({**checked, "result": "match" if checked["match"] else "mismatch"})
    return rows


def line(r: Mapping[str, Any]) -> str:
    if r["result"] in ("gone", "error"):
        return f"#{r['number']} {r['action']} {r['result']}: {r['error']}"
    return (f"#{r['number']} {r['kind']} {r['action']} last={r['last_role']} {r['last_date']} "
            f"expected={r['expected_role']} {r['row_date']} age={r['age_days']}d>={r['window_days']} "
            f"{'match' if r['match'] else 'MISMATCH'}")


def summary(rows: list[dict], results: Mapping[str, Any], requests: list[tuple[str, str, int]],
            started: datetime) -> dict[str, Any]:
    return {"checked_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"), "version": __version__,
            "repo": results["repo"], "as_of": results["as_of"], "checked": len(rows),
            **{result: sum(1 for r in rows if r["result"] == result) for result in RESULTS},
            "get_requests": sum(1 for m, _, _ in requests if m == "GET"),
            "non_get_requests": sum(1 for m, _, _ in requests if m != "GET")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, help="frozen result file (default: [check_results] results)")
    args = parser.parse_args()
    policy, ops = config.load("policy"), config.load("ops")
    cfg = ops["check_results"]
    results = json.loads((args.results or ROOT / cfg["results"]).read_text(encoding="utf-8"))
    started = datetime.now(UTC)
    client = GitHub(policy)
    rows = check(results, client, policy, ops)
    client.save_cache()
    for r in rows:
        print(line(r))
    head = summary(rows, results, client.requests, started)
    head["seconds"] = round((datetime.now(UTC) - started).total_seconds(), 1)
    print(json.dumps(head))
    out = ROOT / cfg["output"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({**head, "rows": rows}, indent=1) + "\n", encoding="utf-8")
    return 1 if head["mismatch"] or head["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
