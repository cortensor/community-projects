"""Deterministic GitHub access for PR Saring.

All reads go through the ``gh`` CLI (already authenticated as Harwansyah),
so no extra token is needed for public repositories. Nothing here calls a
model; these helpers build the evidence pack the agent reasons over.
"""

from __future__ import annotations

import json
import subprocess

MAX_DIFF_CHARS = 12_000
MAX_FILES_SHOWN = 25


class GitHubError(RuntimeError):
    """Raised when a ``gh api`` call fails."""


def _gh_api(*args: str) -> dict | list:
    """Run ``gh api <args>`` and parse the JSON output."""
    proc = subprocess.run(
        ["gh", "api", *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise GitHubError(
            f"gh api {' '.join(args)} failed: {proc.stderr.strip()[:300]}"
        )
    return json.loads(proc.stdout or "null")


def _gh_api_text(*args: str) -> str:
    """Run ``gh api`` and return raw text (for diffs)."""
    proc = subprocess.run(
        ["gh", "api", *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise GitHubError(
            f"gh api {' '.join(args)} failed: {proc.stderr.strip()[:300]}"
        )
    return proc.stdout


def get_pr(owner: str, repo: str, number: int) -> dict:
    """Fetch PR metadata (title, body, state, author, counts)."""
    return _gh_api(f"repos/{owner}/{repo}/pulls/{number}")  # type: ignore[return-value]


def list_pr_files(owner: str, repo: str, number: int) -> list[dict]:
    """Fetch the list of files changed by the PR."""
    out = _gh_api(f"repos/{owner}/{repo}/pulls/{number}/files?per_page=100")
    return out if isinstance(out, list) else []


def get_pr_diff(owner: str, repo: str, number: int) -> str:
    """Fetch the unified diff of the PR (may be large; caller truncates)."""
    return _gh_api_text(
        "-H", "Accept: application/vnd.github.diff",
        f"repos/{owner}/{repo}/pulls/{number}",
    )


def truncate_diff(diff: str, limit: int = MAX_DIFF_CHARS) -> tuple[str, bool]:
    """Cap the diff to ``limit`` chars, cutting at a line boundary."""
    if len(diff) <= limit:
        return diff, False
    cut = diff[:limit]
    last_nl = cut.rfind("\n")
    if last_nl > limit // 2:
        cut = cut[:last_nl]
    suffix = (
        f"\n... [diff truncated: showing first {len(cut)} "
        f"of {len(diff)} chars] ..."
    )
    return cut + suffix, True


def evidence_pack(owner: str, repo: str, number: int) -> dict:
    """Build the compact evidence pack the agent reasons over."""
    pr = get_pr(owner, repo, number)
    files = list_pr_files(owner, repo, number)
    diff = get_pr_diff(owner, repo, number)
    diff, truncated = truncate_diff(diff)
    shown_files = [
        {
            "filename": f.get("filename", ""),
            "status": f.get("status", ""),
            "additions": f.get("additions", 0),
            "deletions": f.get("deletions", 0),
        }
        for f in files[:MAX_FILES_SHOWN]
    ]
    return {
        "repo": f"{owner}/{repo}",
        "number": number,
        "title": pr.get("title", ""),
        "author": (pr.get("user") or {}).get("login", ""),
        "state": pr.get("state", ""),
        "body": (pr.get("body") or "")[:1500],
        "additions": pr.get("additions", 0),
        "deletions": pr.get("deletions", 0),
        "changed_files": pr.get("changed_files", len(files)),
        "files": shown_files,
        "files_truncated": len(files) > MAX_FILES_SHOWN,
        "diff": diff,
        "diff_truncated": truncated,
        "diff_chars": len(diff),
    }


def post_pr_comment(owner: str, repo: str, number: int, body: str) -> dict:
    """Post a comment on the PR (issue comment endpoint)."""
    return _gh_api(  # type: ignore[return-value]
        f"repos/{owner}/{repo}/issues/{number}/comments",
        "-f", f"body={body}",
    )


def render_comment(review: dict, repo: str, number: int) -> str:
    """Render the review as a GitHub PR comment body."""
    checks = review.get("checks", {})
    lines = [
        "## PR Saring review",
        "",
        f"**Verdict: {review.get('verdict', 'comment')}** — {review.get('summary', '')}",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Tests included | {'yes' if checks.get('has_tests') else 'no'} |",
        f"| Docs updated | {'yes' if checks.get('docs_updated') else 'no'} |",
        f"| Secrets risk | {'YES — see findings' if checks.get('secrets_risk') else 'no'} |",
        f"| Breaking change | {'yes' if checks.get('breaking_change') else 'no'} |",
        "",
    ]
    findings = review.get("findings", [])
    if findings:
        lines.append("### Findings")
        lines.append("")
        for f in findings:
            loc = f.get("file", "")
            if f.get("line"):
                loc += f":{f['line']}"
            lines.append(
                f"- **[{f.get('severity', '')}/{f.get('category', '')}]** `{loc}` — "
                f"{f.get('summary', '')}"
            )
            if f.get("suggestion"):
                lines.append(f"  - Suggestion: {f['suggestion']}")
        lines.append("")
    else:
        lines.append("No findings — the diff looks clean.")
        lines.append("")
    if checks.get("notes"):
        lines.append(f"_Notes: {checks['notes']}_")
        lines.append("")
    lines.append(
        f"_Reviewed by PR Saring (OpenMinion 0.1) on `{repo}` PR #{number}. "
        "Automated review — please verify before acting._"
    )
    return "\n".join(lines)
