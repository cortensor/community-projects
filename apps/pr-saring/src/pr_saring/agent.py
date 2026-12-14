"""Agent orchestration for PR Saring.

Two agents, two jobs (delegation by design):

1. **Investigator** — reads the PR with read-only tools and ends by
   calling ``submit_review`` with the structured verdict. It never writes
   to disk or to GitHub.
2. **Publisher** (only with ``--post``) — a second agent whose only tool
   is the dangerous ``post_review_comment``. It can only post after the
   human approves in the approval prompt.

Both runs share one OpenMinion session per PR (``pr-saring-<owner>-<repo>-
pr<N>``), so a re-review continues the same conversation instead of
starting from zero.
"""

from __future__ import annotations

import time

from openminion import Agent, ProviderError

from . import github, memory
from .config import ensure_config, resolve_provider
from .models import PRReview
from .report import write_report
from .tools import RunContext, make_publisher_tools, make_tools

INVESTIGATOR_INSTRUCTIONS = """You are PR Saring, a careful code-review agent.
Review the pull request with the tools. Rules:
- Use get_pr, list_pr_files and get_pr_diff to inspect the change. Prefer
  the diff over guessing. If the diff was truncated, fetch it again with a
  smaller max_chars or focus on the files that matter.
- Call recall_past_reviews first: if this PR was reviewed before, say what
  changed since then and do not repeat a stale verdict blindly.
- Judge only what the diff shows. Do not invent files, tests or behaviour
  that are not in the diff.
- Be specific: every finding needs a file, a severity, a category, short
  evidence quoted from the diff, and a concrete suggestion.
- Verdict: "approve" when the change is clean and tested, "request-changes"
  when a blocker or major finding exists, "comment" otherwise.
- When you are done, call submit_review exactly once with the full verdict.
  That call ends the review; do not write files or post anything yourself.
"""


def make_approval_callback(auto_approve: bool):
    """Build the approval callback for dangerous/confirmed tools.

    Interactive mode prints the request and asks y/N on stdin.
    ``--auto-approve`` approves automatically (CI / recorded demo runs)
    and logs the decision.
    """

    def approve(tool_name: str, args: dict, approval_id: str) -> bool:
        print(f"\n[approval {approval_id}] tool={tool_name}")
        print(f"  args: {str(args)[:600]}")
        if auto_approve:
            print("  -> auto-approved (--auto-approve)")
            return True
        try:
            answer = input("  Approve this tool call? [y/N] ").strip().lower()
        except EOFError:
            return False
        ok = answer in ("y", "yes")
        print(f"  -> {'approved' if ok else 'denied'}")
        return ok

    return approve


def run_review(
    owner: str,
    repo: str,
    number: int,
    *,
    workdir: str,
    auto_approve: bool = False,
) -> dict:
    """Run the investigator agent and persist the review. Returns a record."""
    provider = resolve_provider()
    if not provider["api_key"]:
        raise RuntimeError(
            "No API key for provider "
            f"'{provider['name']}'. Set OPENAI_COMPATIBLE_API_KEY, or for "
            "github-models set GITHUB_TOKEN / run `gh auth login`."
        )
    config_path = ensure_config(workdir, provider)
    ctx = RunContext(
        owner=owner,
        repo=repo,
        number=number,
        workdir=workdir,
        memory_path=f"{workdir}/memory.json",
    )
    pack = github.evidence_pack(owner, repo, number)
    session_id = f"pr-saring-{owner}-{repo}-pr{number}"
    prompt = (
        f"Review pull request #{number} on {owner}/{repo}: "
        f"'{pack['title']}' by {pack['author']} "
        f"(+{pack['additions']} -{pack['deletions']}, "
        f"{pack['changed_files']} files).\n\n"
        f"Files changed:\n"
        + "\n".join(
            f"- {f['filename']} ({f['status']}, "
            f"+{f['additions']} -{f['deletions']})"
            for f in pack["files"]
        )
        + f"\n\nPR body (truncated):\n{pack['body']}\n\n"
        + ("(diff truncated in the evidence pack; use get_pr_diff to read it)\n"
           if pack["diff_truncated"] else "")
        + "Use the tools to inspect the diff, then submit the review."
    )
    started = time.time()
    try:
        with Agent(
            config_path=config_path,
            agent_id="pr-saring",
            instructions=INVESTIGATOR_INSTRUCTIONS,
            tools=make_tools(ctx),
            forced_tools=["submit_review"],
            session_id=session_id,
        ) as agent:
            result = agent.run(
                prompt,
                timeout_seconds=600,
                approval_callback=make_approval_callback(auto_approve),
            )
    except ProviderError as exc:
        raise RuntimeError(f"model provider failed: {exc.code}: {exc.message}") from exc
    review = ctx.capture.get("review")
    if not isinstance(review, PRReview):
        raise RuntimeError(
            "investigator finished without submitting a review "
            f"(reply was: {result.text[:300]!r})"
        )
    run_dir = f"{workdir}/runs/{owner}-{repo}-pr{number}"
    paths = write_report(
        review, repo=ctx.slug, number=number, title=pack["title"],
        author=pack["author"], model=provider["model"], run_dir=run_dir,
    )
    data = memory.load(ctx.memory_path)
    memory.record(
        data, repo=ctx.slug, number=number, title=pack["title"],
        verdict=review.verdict, findings_count=len(review.findings),
        model=provider["model"], run_dir=run_dir,
    )
    memory.save(data, ctx.memory_path)
    return {
        "repo": ctx.slug,
        "number": number,
        "title": pack["title"],
        "author": pack["author"],
        "verdict": review.verdict,
        "findings_count": len(review.findings),
        "model": provider["model"],
        "provider": provider["name"],
        "session_id": session_id,
        "run_dir": run_dir,
        "paths": paths,
        "seconds": round(time.time() - started, 1),
        "stats": result.stats,
        "review": review.model_dump(),
    }


def run_publish(
    owner: str,
    repo: str,
    number: int,
    comment_body: str,
    *,
    workdir: str,
    auto_approve: bool = False,
) -> dict:
    """Run the publisher agent: post the review comment (human-approved)."""
    provider = resolve_provider()
    config_path = ensure_config(workdir, provider)
    ctx = RunContext(
        owner=owner,
        repo=repo,
        number=number,
        workdir=workdir,
        memory_path=f"{workdir}/memory.json",
    )
    session_id = f"pr-saring-{owner}-{repo}-pr{number}"
    prompt = (
        f"Post the review below as a comment on pull request #{number} "
        f"on {owner}/{repo}, using the post_review_comment tool with the "
        f"exact body given. Do not change the verdict or findings.\n\n"
        f"--- comment body ---\n{comment_body}\n--- end ---"
    )
    started = time.time()
    try:
        with Agent(
            config_path=config_path,
            agent_id="pr-saring",
            instructions=(
                "You are the publisher. Post the given review comment "
                "with post_review_comment and then stop. Never edit the "
                "review content."
            ),
            tools=make_publisher_tools(ctx),
            forced_tools=["post_review_comment"],
            session_id=session_id,
        ) as agent:
            result = agent.run(
                prompt,
                timeout_seconds=300,
                approval_callback=make_approval_callback(auto_approve),
            )
    except ProviderError as exc:
        raise RuntimeError(f"model provider failed: {exc.code}: {exc.message}") from exc
    return {
        "posted": True,
        "reply": result.text,
        "seconds": round(time.time() - started, 1),
        "stats": result.stats,
    }
