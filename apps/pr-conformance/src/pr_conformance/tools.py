"""The tools the agent is given. Each one is a plain Python function."""

from __future__ import annotations

import json
from pathlib import Path

from openminion import tool

from pr_conformance.checklist import check_snapshot
from pr_conformance import github


def _payload(*, pr: int | None, names: list[str], files: dict[str, str],
             app_dir: str | None, meta: dict) -> dict:
    """Shape the checklist result plus the note excerpts the model needs."""
    result = check_snapshot(
        pr=pr,
        names=names,
        files=files,
        app_dir=app_dir,
        extra_text=meta.get("body", ""),
    )
    payload = result.as_dict()
    payload["title"] = meta.get("title", "")
    payload["author"] = meta.get("author", "")
    payload["body_excerpt"] = (meta.get("body") or "")[:1500]
    payload["notes"] = {
        name.rsplit("/", 1)[-1]: body[:1500]
        for name, body in files.items()
        if name.rsplit("/", 1)[-1]
        in {"README.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md"}
    }
    return payload


@tool(min_scope="READ_ONLY", idempotent=True)
def list_open_pulls(repo: str, limit: int = 10) -> list[dict]:
    """List open pull requests in a GitHub repository, newest first.

    Args:
        repo: Repository in owner/name form, for example cortensor/community-projects.
        limit: How many pull requests to return, 1 to 100.
    """
    return github.list_open_pulls(repo, limit)


@tool(min_scope="READ_ONLY", idempotent=True)
def check_pull(repo: str, pr_number: int) -> dict:
    """Run the Hackathon #5 checklist against one live pull request.

    Returns the score, every criterion with pass or fail, the gaps, and short
    excerpts of the README and the two required notes.

    Args:
        repo: Repository in owner/name form.
        pr_number: Pull request number.
    """
    snap = github.snapshot(repo, pr_number)
    return _payload(
        pr=pr_number,
        names=snap["names"],
        files=snap["files"],
        app_dir=snap["app_dir"],
        meta=snap["meta"],
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def check_saved_pull(fixture: str) -> dict:
    """Run the same checklist against a saved snapshot file, with no network.

    Use this when the review must be reproducible offline or when GitHub is
    rate limited.

    Args:
        fixture: Path to a snapshot saved by `pr-conformance fixture`.
    """
    data = json.loads(Path(fixture).read_text(encoding="utf-8"))
    return _payload(
        pr=data.get("pr"),
        names=data["names"],
        files=data["files"],
        app_dir=data.get("app_dir"),
        meta=data.get("meta") or {},
    )


@tool
def save_review(pr_number: int, verdict_json: str, out_dir: str = "reviews") -> str:
    """Write the review verdict to a local file. Asks the operator first.

    Args:
        pr_number: Pull request number the verdict belongs to.
        verdict_json: The verdict as a JSON string.
        out_dir: Directory that receives the file.
    """
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"pr-{pr_number}.json"
    path.write_text(verdict_json, encoding="utf-8")
    return str(path.resolve())
