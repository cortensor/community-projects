"""Re-check the FOLLOW_UP_DUE items of one live digest against GitHub: the issue and its pull requests (ADR 0025, 0026).

For each FOLLOW_UP_DUE item (at most `config/ops.toml [audit] max_threads`) the script reads the issue, its
timeline and its linked pull requests with GET requests only (linked = cross-referenced in the issue timeline, or
naming the issue in an open pull request of `--snapshot`; read through `followthrough.pr_activity`, so the audit
and the sweep find the same pull requests). Every event after the digest's `as_of` is ignored. One verdict:

- due: a maintainer acted last, at least `follow_up_days` before as_of (issue or open pull request)
- replied: the contributor answered on the issue after the last maintainer request
- replied_in_pr: the contributor answered only in a linked open pull request (commit, comment, review reply)
- merged: a linked pull request was merged after the last maintainer request and none is still open
- early: a maintainer acted last, fewer than `follow_up_days` before as_of
- no_request: no maintainer comment or review on the thread or its open pull requests before as_of
- error: GitHub did not answer for this thread

Maintainer on the issue = `author_association` in `[audit] maintainer_associations` (not the thread author);
in a pull request = the `maintainer` flag `pr_activity` records. Contributor = the thread author on the issue, and
any non-maintainer in a linked pull request. The printed JSON holds counts only, split by digest `source`
(label / reading). Thread numbers go only to `--detail`, a file outside git.

    uv run python scripts/follow_up_audit.py out/<YYYY-MM-DD>/digest.json [--snapshot <snapshot.json>] \\
        [--detail out/<YYYY-MM-DD>/audit-detail.json]
"""

from __future__ import annotations

import argparse
import collections
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from followthrough import config, pr_activity
from followthrough.github import GitHub, GitHubError
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]
DUE_ACTION = "FOLLOW_UP_DUE"
VERDICTS = ("due", "replied", "replied_in_pr", "merged", "early", "no_request", "error")
NO_SNAPSHOT: dict[str, Any] = {"threads": []}


def _events(issue: dict[str, Any], timeline: list[dict[str, Any]], audit_cfg: dict[str, Any]) -> list[tuple]:
    """(time, role) for every maintainer request and contributor event; role is 'maintainer' or 'contributor'."""
    author = ((issue.get("user") or {}).get("login") or "").lower()
    maintainer = set(audit_cfg["maintainer_associations"])
    review_states = {s.lower() for s in audit_cfg["review_states"]}
    out: list[tuple] = [(parse_ts(issue["created_at"]), "contributor")]
    for event in timeline:
        kind = event.get("event")
        if kind == "committed":
            if "pull_request" in issue and (event.get("author") or {}).get("date"):
                out.append((parse_ts(event["author"]["date"]), "contributor"))
            continue
        if kind == "commented":
            when = event.get("created_at")
        elif kind == "reviewed":
            when = event.get("submitted_at")
        else:
            continue
        if not when:
            continue
        login = ((event.get("user") or {}).get("login") or "").lower()
        if login == author:
            out.append((parse_ts(when), "contributor"))
        elif event.get("author_association") in maintainer:
            if kind == "reviewed" and (event.get("state") or "").lower() not in review_states:
                continue
            out.append((parse_ts(when), "maintainer"))
    return out


def pr_events(activity: dict[str, Any], own: int | None = None) -> list[tuple]:
    """(time, role, pull request) for every event in a linked pull request that was open at as_of.

    `own` = the audited thread's number when it is a pull request itself: its events are already read from its
    timeline with the audit's own rules (an approval is not a request), so they are left out here."""
    open_prs = {p["pr"] for p in activity["prs"] if p["state"] == "open" and p["pr"] != own}
    return [(parse_ts(e["at"]), "maintainer" if e["maintainer"] else "contributor", e["pr"])
            for e in activity["events"] if e["pr"] in open_prs]


def verdict(events: list[tuple], as_of: datetime, follow_up_days: int,
            prs: list[dict[str, Any]] | tuple = ()) -> tuple[str, datetime | None]:
    """One verdict from (time, role[, pull request]) events; a third item names the pull request, absent = the issue.

    `prs` = the linked pull requests ({pr, state, merged_at}); events after as_of do not count."""
    seen = [(e[0], e[1], e[2] if len(e) > 2 else None) for e in events if e[0] <= as_of]
    requests = [when for when, role, _ in seen if role == "maintainer"]
    if not requests:
        return "no_request", None
    last_request = max(requests)
    answers = [(when, where) for when, role, where in seen if role == "contributor" and when > last_request]
    if any(where is None for _, where in answers):
        return "replied", last_request
    if answers:
        return "replied_in_pr", last_request
    merged = [p for p in prs if p["state"] == "merged" and parse_ts(p["merged_at"]) > last_request]
    if merged and not any(p["state"] == "open" for p in prs):
        return "merged", last_request
    if as_of - last_request >= timedelta(days=follow_up_days):
        return "due", last_request
    return "early", last_request


def _activity(collector: Any, snapshot: dict[str, Any], issue: dict[str, Any]) -> dict[str, Any]:
    thread = {"number": issue["number"], "created_at": issue["created_at"], "is_pr": "pull_request" in issue}
    return collector.thread(snapshot, thread)


def audit(digest: dict[str, Any], client: Any, policy: dict[str, Any], ops: dict[str, Any],
          snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    """Counts for the public report; per-thread rows under `_detail` (never printed, see `public`)."""
    audit_cfg = ops["audit"]
    days = int(policy["windows"]["follow_up_days"])
    as_of = parse_ts(digest["as_of"])
    owner, repo = digest["repo"].split("/", 1)
    due_items = [i for i in digest["items"] if i["action"] == DUE_ACTION]
    picked = due_items[: int(audit_cfg["max_threads"])]
    verdicts: collections.Counter = collections.Counter()
    by_source: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    detail: list[dict[str, Any]] = []
    collector = pr_activity.Collector(client, owner, repo, as_of, policy)
    matches = changed = 0
    for item in picked:
        request: datetime | None = None
        prs: list[int] = []
        issue_only = "error"
        try:
            issue = client.issue(owner, repo, item["number"])
            activity = _activity(collector, snapshot or NO_SNAPSHOT, issue)
            prs = [p["pr"] for p in activity["prs"]]
            on_issue = _events(issue, client.timeline(owner, repo, item["number"]), audit_cfg)
            found, request = verdict(on_issue + pr_events(activity, item["number"]), as_of, days, activity["prs"])
            issue_only = verdict(on_issue, as_of, days)[0]
        except GitHubError:
            found = "error"
        requested_on = (item.get("dates") or {}).get("requested_on")
        same_day = bool(found == "due" and request and requested_on and request.date().isoformat() == requested_on)
        matches += same_day
        changed += found != issue_only
        verdicts[found] += 1
        by_source[str(item.get("source"))][found] += 1
        detail.append({"number": item["number"], "source": item.get("source"), "verdict": found,
                       "issue_only": issue_only, "prs": prs, "last_request": request.isoformat() if request else None,
                       "digest_requested_on": requested_on, "same_day": same_day})
    return {
        "as_of": digest["as_of"],
        "follow_up_days": days,
        "maintainer_associations": list(audit_cfg["maintainer_associations"]),
        "follow_up_due_in_digest": len(due_items),
        "audited": len(picked),
        "not_audited": len(due_items) - len(picked),
        "verdicts": {v: verdicts[v] for v in VERDICTS},
        "by_source": {src: {v: counts[v] for v in VERDICTS} for src, counts in sorted(by_source.items())},
        "requested_on_matches": matches,
        "changed_by_pull_requests": changed,  # verdict differs from the one the issue alone gives
        "_detail": detail,
    }


def public(report: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in report.items() if not k.startswith("_")}


def check_detail_path(path: Path, policy: dict[str, Any]) -> None:
    """The per-thread file names third-party threads: only outside the repo or under the ignored output dir."""
    target = path.resolve()
    if not target.is_relative_to(ROOT) or target.is_relative_to((ROOT / policy["sweep"]["output_dir"]).resolve()):
        return
    raise SystemExit(f"--detail must be outside the repository or under {policy['sweep']['output_dir']}/")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("digest", type=Path, help="digest.json of a live sweep")
    parser.add_argument("--snapshot", type=Path, help="snapshot of the same sweep: its open pull requests that name "
                        "an issue count as linked (0 extra requests)")
    parser.add_argument("--detail", type=Path, help="per-thread rows (thread numbers); outside git only")
    args = parser.parse_args()
    policy, ops = config.load("policy"), config.load("ops")
    if args.detail:
        check_detail_path(args.detail, policy)
    digest = json.loads(args.digest.read_text(encoding="utf-8"))
    client = GitHub(policy)
    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8")) if args.snapshot else None
    report = audit(digest, client, policy, ops, snapshot)
    client.save_cache()
    report["get_requests"] = len(client.requests)
    if args.detail:
        args.detail.parent.mkdir(parents=True, exist_ok=True)
        args.detail.write_text(json.dumps(report["_detail"], indent=1) + "\n", encoding="utf-8")
    print(json.dumps(public(report), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
