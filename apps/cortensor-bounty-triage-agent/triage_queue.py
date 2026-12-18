"""Rank verified issue snapshots. Run without arguments for the offline demo."""

import argparse
import asyncio
import json
import re
import sys
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

from agent import (
    GitHubSnapshotError,
    TURN_TIMEOUT_NOTICE,
    TurnTimeoutError,
    IssueInputError,
    explain_competition,
    fetch_github_issue,
    provider_pause,
    quota_notice,
    run_triage_with_details,
)
from replay import replay
from pr_references import fetch_timeline, apply_timeline

ROOT = Path(__file__).resolve().parent / "examples"
ACTIONS = {
    "Investigate": "Reproduce first. Ask for scope before coding.",
    "Coordinate": "Ask the owner about scope before starting work.",
    "Verify release": "Check the released package instead of duplicating the fix.",
    "Skip": "Read the existing discussion or resolution.",
}
FIELDS = (
    "repo",
    "issue_number",
    "title",
    "state",
    "comments",
    "attempt_claim_count",
    "assignees",
    "updated_at",
    "labels",
)


def compact(data):
    """Omit excerpts, session IDs and unrelated tool fields from local exports."""
    return {
        **data,
        "issue": {
            k: data["issue"][k]
            for k in (*FIELDS, "discussion")
            if k in data["issue"]
        },
        "runtime": {k: v for k, v in data["runtime"].items() if k != "session_id"},
    }


def discussion_links(item, url):
    """Derive links locally, keeping one link per distinct public comment."""
    pointers = item.get("discussion", {})
    labels = {
        "team": "Repository team comment",
        "assignee": "Assignee comment",
        "signal": "Competition signal",
        "latest": "Latest comment",
    }
    if not isinstance(pointers, dict) or pointers.keys() - labels.keys():
        raise ValueError("Invalid discussion pointers")
    grouped = {}
    for key, label in labels.items():
        if key not in pointers:
            continue
        number = pointers[key]
        if type(number) is not int or number <= 0:
            raise ValueError("Invalid GitHub comment ID")
        grouped.setdefault(number, []).append(label)
    if (
        len(grouped) > item["comments"]
        or ("signal" in pointers and not item["attempt_claim_count"])
        or ("assignee" in pointers and not item["assignees"])
    ):
        raise ValueError("Discussion pointers conflict with issue counts")
    return [
        {"label": " / ".join(names), "url": f"{url}#issuecomment-{number}"}
        for number, names in grouped.items()
    ]


def inspect_record(data):
    report = replay(data)
    item = data["issue"]
    if (
        not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", report.repo)
        or report.issue_number < 1
    ):
        raise ValueError("Invalid GitHub identity")
    if item["state"] not in ("open", "closed") or not isinstance(
        item["assignees"], list
    ):
        raise ValueError("Invalid snapshot")
    if (
        any(
            type(item[k]) is not int or item[k] < 0
            for k in ("comments", "attempt_claim_count")
        )
        or item["attempt_claim_count"] > item["comments"]
    ):
        raise ValueError("Invalid counts")
    stamp = datetime.fromisoformat(data["runtime"]["fetched_at"])
    if stamp.tzinfo is None:
        raise ValueError("Missing capture timezone")
    labels = item.get("labels", [])
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        raise ValueError("Invalid labels")
    action = {"GO": "Investigate", "SKIP": "Skip", "NEEDS_INFO": "Coordinate"}[
        report.verdict
    ]
    reason = ACTIONS[action]
    if action == "Coordinate" and not item["assignees"]:
        reason = "Check the discussion for active work and ask a maintainer about scope."
    _, _, basis = explain_competition(
        item["state"], item["comments"], item["attempt_claim_count"], bool(item["assignees"])
    )
    if item["state"] == "open" and report.repo.lower() == "openminion/openminion":
        if "status:awaiting-release" in labels:
            action = "Verify release"
            reason = "status:awaiting-release. " + ACTIONS[action]
        elif "status:maintainer-investigation" in labels:
            action = "Coordinate"
            reason = "status:maintainer-investigation. " + ACTIONS[action]
        elif action != "Skip" and "status:contributor-in-progress" in labels:
            action = "Coordinate"
            reason = (
                "status:contributor-in-progress. A contributor has claimed the fix. "
                "Check their ETA and coordinate before starting."
            )
        elif action != "Skip" and "status:awaiting-contributor" in labels:
            action = "Coordinate"
            reason = (
                "status:awaiting-contributor. Check who received the invitation "
                "and wait for explicit maintainer approval before coding."
            )
    row = {
        "repo": report.repo,
        "number": report.issue_number,
        "title": item["title"],
        "url": f"https://github.com/{report.repo}/issues/{report.issue_number}",
        "action": action,
        "reason": reason,
        "rule_basis": basis,
        "verdict": report.verdict,
        "summary": report.summary,
        "state": item["state"],
        "owners": item["assignees"],
        "signals": item["attempt_claim_count"],
        "comments": item["comments"],
        "captured": data["runtime"]["fetched_at"],
        "run_id": data["runtime"]["turns"][-1]["run_id"],
    }
    if "discussion" in item:
        row["discussion"] = discussion_links(item, row["url"])
    if "timeline" in data:
        row = apply_timeline(row, data["timeline"])
    if row["action"] in ("Investigate", "Coordinate") and any(
        label.casefold() == "enhancement" for label in labels
    ):
        row["reason"] += (
            " Feature request. Check the current version's defaults and available"
            " options before trying the model's suggested test."
        )
    return stamp.astimezone(timezone.utc), row


def rank(records):
    groups = {}
    audits = {}
    for data in records:
        when, row = inspect_record(data)
        key = (row["repo"].lower(), row["number"])
        versions = groups.setdefault(key, {})
        checks = audits.setdefault(key, {})
        # A resumed run may refresh only its timeline. Keep one model decision.
        snapshot = {k: v for k, v in data.items() if k != "timeline"}
        previous = versions.get(when)
        if previous and previous[0] != snapshot:
            raise ValueError("Ambiguous captures at the same time")
        checked = None
        if "timeline" in row:
            audit = row["timeline"]
            checked = datetime.fromisoformat(audit["checked_at"])
            if checks.setdefault(checked, audit) != audit:
                raise ValueError("Ambiguous timelines at the same time")
        if previous and previous[2] and (not checked or previous[2] >= checked):
            continue
        versions[when] = snapshot, row, checked
    rows = []
    for key, versions in groups.items():
        latest = max(versions)
        snapshot, current, checked = versions[latest]
        # A resumed older inference can carry the newest issue-level PR check.
        newest = max(audits[key], default=None)
        if newest and newest >= latest and newest != checked:
            _, base = inspect_record(snapshot)
            current = apply_timeline(base, audits[key][newest])
        history = [versions[k][1] for k in sorted(versions) if k != latest]
        rows.append({**current, "history": history})
    return sorted(
        rows,
        key=lambda x: (
            list(ACTIONS).index(x["action"]),
            x["signals"],
            x["comments"],
            x["repo"].lower(),
            x["number"],
        ),
    )


def read_evidence(path):
    """Identify a damaged capture without printing the payload or local home path."""
    name = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path.name
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {name} at line {exc.lineno}, column {exc.colno}. "
            "Restore the original file and retry."
        ) from None
    except UnicodeDecodeError:
        raise ValueError(
            f"Invalid UTF-8 in {name}. Restore the original file and retry."
        ) from None


def load_records(folder):
    if (folder / ".in-progress").exists() or any(folder.glob("*.pending")):
        raise ValueError(f"Unfinished batch in {folder}. Resume into a fresh folder.")
    if (folder / "manual-review.txt").exists():
        raise ValueError(
            f"Partial batch in {folder}. Resolve the manual review list before combining history."
        )
    paths = sorted(folder.glob("*.json"))
    if not paths:
        raise ValueError(f"No JSON captures in {folder}")
    records = []
    for path in paths:
        data = read_evidence(path)
        if isinstance(data, dict) and "queue" in data and "issue" not in data:
            raise ValueError(
                f"{path.name} is a queue summary. Keep --json output outside "
                "the --save folder and use that folder as --history."
            )
        try:
            inspect_record(data)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
            raise ValueError(
                f"Cannot verify {path.name}. Restore the original issue capture "
                "or use a complete --save folder."
            ) from None
        records.append(data)
    return records


def demo():
    records = [
        read_evidence(ROOT / f"issue-{n}.json")
        for n in (1218, 1236, 327)
    ] + load_records(ROOT / "queue")

    refs = read_evidence(ROOT / "pr-references.json")
    # The timeline observations were made after the model captures.
    latest = {}
    for data in records:
        key = (data["issue"]["repo"], data["issue"]["issue_number"])
        if key not in latest or datetime.fromisoformat(
            data["runtime"]["fetched_at"]
        ) > datetime.fromisoformat(latest[key]["runtime"]["fetched_at"]):
            latest[key] = data
    for ref in refs:
        key = (ref["repo"], ref["issue"])
        if key not in latest or "timeline" in latest[key]:
            raise ValueError("Unmatched or repeated timeline")
        latest[key]["timeline"] = ref
    if len(latest) != len(refs):
        raise ValueError("Missing timeline")
    # The later captures carry their own timelines. Keep the earlier audits attached.
    return records + load_records(ROOT / "assigned") + load_records(ROOT / "workflow")


def save_checkpoint(pending, data):
    temporary = pending.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    temporary.replace(pending)


def reusable_record(source, repo, n, *, pending=None, deferred=False):
    """Keep validated answers recoverable until GitHub confirms their freshness."""
    for suffix in ("pending", "json"):
        path = source / f"issue-{n}.{suffix}"
        if not path.is_file():
            continue
        saved = read_evidence(path)
        inspect_record(saved)
        issue = saved["issue"]
        if (issue["repo"].casefold(), issue["issue_number"]) != (repo.casefold(), n):
            raise ValueError("Resume source belongs to another issue")
        # An interrupted refresh must not lose the only copy in the new batch.
        saved.pop("timeline", None)
        saved = compact(saved)
        if pending is not None:
            save_checkpoint(pending, saved)
        if deferred:
            return None
        fresh = fetch_github_issue(repo, n)
        if issue.get("discussion") != fresh.get("discussion") or any(
            k not in issue or k not in fresh or fresh[k] != issue[k] for k in FIELDS
        ):
            if pending is not None:
                pending.unlink()
            return None
        return saved
    return None


async def collect(repo, numbers, folder, check_prs=False, resume=None):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo) or any(
        n < 1 for n in numbers
    ):
        raise ValueError("Expected owner/repository and positive issue numbers")
    if resume is not None and (not check_prs or not resume.is_dir()):
        raise ValueError("Resume requires --check-prs and an existing capture folder")
    folder.mkdir(parents=True, exist_ok=False)
    marker = folder / ".in-progress"
    marker.touch()
    records, errors = [], []
    github_block = model_block = None
    for n in dict.fromkeys(numbers):
        stage = "GitHub or model request failed"
        try:
            data = None
            pending = folder / f"issue-{n}.pending"
            if resume is not None:
                stage = "Could not verify the previous record against GitHub"
                data = await asyncio.to_thread(
                    reusable_record,
                    resume,
                    repo,
                    n,
                    pending=pending,
                    deferred=bool(github_block),
                )
            if data is None:
                # A valid checkpoint needs GitHub but no new model request.
                pause = github_block or model_block
                if pause:
                    errors.append(
                        {
                            "number": n,
                            "error": "Deferred",
                            "reason": "Triage deferred. " + pause,
                            "action": "Manual review required",
                        }
                    )
                    continue
                stage = "GitHub or model request failed"
                data = compact(await run_triage_with_details(repo, n))
            stage = {
                "fallback": "No valid model verdict after retry",
                "conflict": "Model disagrees with the local rules",
            }.get(data["verification"]["status"], "Snapshot failed replay")
            inspect_record(data)
            if check_prs:
                stage = "Could not save the verified checkpoint"
                if not pending.exists():
                    save_checkpoint(pending, data)
                stage = "GitHub timeline unavailable or incomplete"
                data["timeline"] = await asyncio.to_thread(fetch_timeline, repo, n)
                inspect_record(data)
        except Exception as exc:
            github_block = github_block or quota_notice(exc)
            failure = provider_pause(exc)
            if failure:
                model_block = failure
            if isinstance(exc, (IssueInputError, GitHubSnapshotError)):
                stage = str(exc)
            if isinstance(exc, TurnTimeoutError):
                stage = TURN_TIMEOUT_NOTICE
            stage = github_block or failure or stage
            errors.append(
                {
                    "number": n,
                    "error": type(exc).__name__,
                    "reason": stage,
                    "action": "Manual review required",
                }
            )
            continue
        (folder / f"issue-{n}.json").write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf8"
        )
        if check_prs:
            pending.unlink()
        records.append(data)
    if errors:
        (folder / "manual-review.txt").write_text(
            json.dumps(errors, indent=2) + "\n", encoding="utf8"
        )
    marker.unlink()
    return records, errors


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo")
    p.add_argument(
        "--resume",
        type=Path,
        help="Reuse verified reports from a prior batch after rechecking GitHub. Requires --check-prs and a new --save folder.",
    )
    p.add_argument(
        "--check-prs",
        action="store_true",
        help="Also check public PR cross-references for each live issue",
    )
    p.add_argument("--issues", nargs="+", type=int)
    p.add_argument("--save", type=Path, help="New directory for verified snapshots")
    p.add_argument(
        "--history", type=Path, nargs="+", help="Previous capture directories"
    )
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--html", type=Path, help="Write a new offline report for a complete batch"
    )
    args = p.parse_args()
    live = bool(args.repo or args.issues or args.save)
    if args.resume is not None and (not args.check_prs or not args.resume.is_dir()):
        p.error("--resume requires --check-prs and an existing folder")
    if args.check_prs and not live:
        p.error("--check-prs requires a live batch")
    if live and not (args.repo and args.issues and args.save):
        p.error("Supply --repo, --issues and --save together")
    if live and args.html:
        # Reject predictable failures before spending a model turn. The final
        # exclusive open still protects against concurrent writers.
        dest = args.html
        save = args.save.resolve()
        parent = dest.parent.resolve()
        if dest.exists() or dest.is_symlink() or dest.resolve() in (save, *save.parents):
            p.error("--html requires a new file separate from the --save directory")
        if parent == save:
            if dest.name.lower().endswith((".json", ".pending")) or dest.name.lower() in (
                ".in-progress",
                "manual-review.txt",
            ):
                p.error("--html conflicts with a batch evidence or status file")
        elif not parent.is_dir() and parent not in save.parents:
            p.error("--html parent must exist or be created by --save")
    records, errors = [], []
    try:
        for folder in args.history or []:
            records.extend(load_records(folder))
        # Reject conflicting snapshots before any GitHub or model calls.
        if args.history:
            rows = rank(records)
    except (ValueError, OSError) as exc:
        p.error(f"--history: {exc}")
    if live:
        with redirect_stdout(sys.stderr):
            current, errors = asyncio.run(
                collect(args.repo, args.issues, args.save, args.check_prs, args.resume)
            )
        # Do not silently promote stale evidence after a failed refresh.
        failed = {e["number"] for e in errors}
        records = [
            d
            for d in records
            if not (
                d["issue"]["repo"].lower() == args.repo.lower()
                and d["issue"]["issue_number"] in failed
            )
        ]
        records.extend(current)
    elif not args.history:
        records = demo()
    if live or not args.history:
        rows = rank(records)
    if args.html and not errors:
        from queue_view import render_queue

        page = render_queue(rows)
        with args.html.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(page)
    if args.json:
        print(json.dumps({"queue": rows, "manual_review": errors}, indent=2))
    else:
        for row in rows:
            trail = " -> ".join(v["verdict"] for v in row["history"] + [row])
            print(f"{row['action']} | {row['url']} | {trail} | {row['captured']}")
            print("  Rule | " + row["rule_basis"])
            print("  Action | " + row["reason"])
            for link in row.get("discussion", []):
                print(f"  {link['label']} | {link['url']}")
            print("  Model suggestion | " + row["summary"])
            if "timeline" in row:
                audit = row["timeline"]
                print(
                    f"  Timeline {audit['checked_at']} | {len(audit['references'])} local PRs | {audit['external_pr_count']} external mentions"
                )
                for ref in audit["references"]:
                    print(
                        f"  {ref['state']} https://github.com/{row['repo']}/pull/{ref['number']}"
                    )
        for error in errors:
            print(
                f"Manual review | #{error['number']} | {error['reason']} ({error['error']})",
                file=sys.stderr,
            )
    if errors:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
