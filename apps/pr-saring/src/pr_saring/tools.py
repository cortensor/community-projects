"""OpenMinion tools for PR Saring.

Tools are built by :func:`make_tools` so each run gets tools bound to its
own context (repo, PR, workdir, review capture). Classification:

- ``READ_ONLY`` — fetches from GitHub / memory; the default policy runs
  them without confirmation.
- ``submit_review`` — ``READ_ONLY`` + idempotent: it only stores the
  verdict in memory for the caller. No disk or network effect, so the run
  can always finish. The report is written by the CLI afterwards.
- ``post_review_comment`` — ``dangerous=True``: it posts on GitHub, so the
  SDK always routes it through the approval callback. Only the publisher
  agent gets this tool, and only when the user passed ``--post``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from openminion import tool

from . import github, memory
from .models import PRReview


@dataclass
class RunContext:
    """Per-run state shared by the tools."""

    owner: str
    repo: str
    number: int
    workdir: str
    memory_path: str
    capture: dict = field(default_factory=dict)

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"


def make_tools(ctx: RunContext) -> list:
    """Build the investigator agent's tools for one PR review."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_pr() -> str:
        """Return the pull request metadata (title, body, author, counts)."""
        pr = github.get_pr(ctx.owner, ctx.repo, ctx.number)
        return (
            f"PR #{ctx.number}: {pr.get('title', '')}\n"
            f"author: {(pr.get('user') or {}).get('login', '')} | "
            f"state: {pr.get('state', '')} | "
            f"+{pr.get('additions', 0)} -{pr.get('deletions', 0)} | "
            f"files: {pr.get('changed_files', 0)}\n"
            f"body: {(pr.get('body') or '')[:1200]}"
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_pr_files() -> str:
        """List the files changed by the pull request."""
        files = github.list_pr_files(ctx.owner, ctx.repo, ctx.number)
        lines = [
            f"{f.get('status', '')} {f.get('filename', '')} "
            f"(+{f.get('additions', 0)} -{f.get('deletions', 0)})"
            for f in files
        ]
        return "\n".join(lines) or "(no files)"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_pr_diff(max_chars: int = 12000) -> str:
        """Return the unified diff of the pull request (capped)."""
        diff = github.get_pr_diff(ctx.owner, ctx.repo, ctx.number)
        capped, truncated = github.truncate_diff(diff, limit=max_chars)
        note = " [truncated]" if truncated else ""
        return capped + note

    @tool(min_scope="READ_ONLY", idempotent=True)
    def recall_past_reviews() -> str:
        """Recall past PR Saring reviews for this exact PR and repo."""
        data = memory.load(ctx.memory_path)
        same = memory.recall(data, ctx.slug, ctx.number)
        repo_wide = memory.recall_repo(data, ctx.slug)
        lines = []
        for r in same:
            lines.append(
                f"same PR, {r.get('reviewed_at', '')}: verdict "
                f"{r.get('verdict', '')}, {r.get('findings_count', 0)} findings"
            )
        for r in repo_wide:
            if r not in same:
                lines.append(
                    f"repo PR #{r.get('number')}, {r.get('reviewed_at', '')}: "
                    f"verdict {r.get('verdict', '')}"
                )
        return "\n".join(lines) or "(no past reviews)"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def submit_review(review: PRReview) -> str:
        """Submit the finished structured review verdict.

        Call this exactly once, at the end of the review, with the full
        verdict. It only stores the verdict for the caller; nothing is
        written to disk or posted by this tool.
        """
        ctx.capture["review"] = review
        return (
            f"review captured: verdict={review.verdict}, "
            f"{len(review.findings)} findings"
        )

    return [get_pr, list_pr_files, get_pr_diff, recall_past_reviews, submit_review]


def make_publisher_tools(ctx: RunContext) -> list:
    """Build the publisher agent's tools (posting only)."""

    @tool(dangerous=True)
    def post_review_comment(body: str) -> str:
        """Post the review as a comment on the pull request.

        DANGER: this writes to GitHub. It only runs after a human
        approves it in the approval prompt.
        """
        result = github.post_pr_comment(ctx.owner, ctx.repo, ctx.number, body)
        url = result.get("html_url", "")
        return f"comment posted: {url}"

    return [post_review_comment]
