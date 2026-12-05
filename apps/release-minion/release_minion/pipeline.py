"""The release workflow: draft (agent + read tools) -> ground-check -> repair
(same session) -> human-approved write (agent + write tool + policy)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from openminion import Agent, AgentOutputValidationError

from . import gitdata
from .models import JSON_SHAPE, ReleaseNotes
from .render import render_markdown
from .tools import Workspace, bind, commit_listing, list_release_commits, show_commit, write_changelog
from .validate import GroundingReport, check_grounding, drop_ungrounded, enforce_breaking

DRAFT_INSTRUCTIONS = (
    "You write release notes from git history. Call list_release_commits first. "
    "Group related commits into short user-facing items. Every item must cite the "
    "7-character sha of each commit it describes, and every listed commit must be cited once. "
    "Use category 'breaking' only when a commit says it breaks or removes behavior. "
    "Do not invent changes. Reply with only JSON in this exact shape: " + JSON_SHAPE
)

PUBLISH_INSTRUCTIONS = (
    "You publish validated release notes. Call write_changelog exactly once, then reply "
    "with one short sentence saying whether it was written."
)

Log = Callable[[str], None]


@dataclass
class RunReport:
    rev_range: str
    commits: int
    attempts: int = 0
    grounding: GroundingReport | None = None
    notes: ReleaseNotes | None = None
    markdown: str = ""
    written: bool = False
    publish_reply: str = ""
    tool_calls: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    session_id: str = ""
    invalid_replies: list[str] = field(default_factory=list)
    promoted_breaking: list[str] = field(default_factory=list)


def _draft(agent: Agent, prompt: str, log: Log, raw_sink: list[str] | None = None) -> ReleaseNotes | None:
    try:
        result = agent.run(prompt, timeout_seconds=900)
    except AgentOutputValidationError as exc:
        reason = str(exc.validation_error.errors()[0]["msg"]) if exc.validation_error else str(exc)
        log(f"model reply was not valid ReleaseNotes JSON ({reason}): {exc.raw_text[:160]!r}")
        if raw_sink is not None:
            raw_sink.append(exc.raw_text)
        return None
    log(f"turn stats: {result.stats}")
    return result.output


def run(
    repo: Path,
    version: str,
    since: str | None = None,
    until: str = "HEAD",
    changelog: Path | None = None,
    approve: Callable[[str, dict, str], bool] | None = None,
    config_path: str | None = None,
    model: str | None = None,
    max_repairs: int = 2,
    session_id: str | None = None,
    log: Log = print,
) -> RunReport:
    rev_range = gitdata.resolve_range(repo, since, until)
    ws = Workspace(repo=repo, rev_range=rev_range, changelog_path=changelog or repo / "CHANGELOG.md")
    ws.commits = gitdata.list_commits(repo, rev_range)
    bind(ws)
    report = RunReport(rev_range=rev_range, commits=len(ws.commits))
    session_id = session_id or f"release-minion-{int(time.time())}"
    report.session_id = session_id
    log(f"range {rev_range}: {len(ws.commits)} commits")

    t0 = time.monotonic()
    with Agent(
        name="release-drafter",
        instructions=DRAFT_INSTRUCTIONS,
        output_type=ReleaseNotes,
        tools=[list_release_commits, show_commit],
        forced_tools=["list_release_commits"],
        session_id=session_id,
        config_path=config_path,
        model=model,
    ) as drafter:
        prompt = (
            f"Draft release notes for version {version} of the repository {repo.name}. "
            "Use list_release_commits, then reply with only JSON in this shape: " + JSON_SHAPE
        )
        notes = None
        for attempt in range(1 + max_repairs):
            report.attempts = attempt + 1
            log(f"draft attempt {attempt + 1}")
            candidate = _draft(drafter, prompt, log, report.invalid_replies)
            if candidate is None:
                # Feed back the same ground truth the tool returned, so the repair
                # turn does not depend on tool results surviving in session history.
                prompt = (
                    "Your reply was not valid JSON. Here are the release commits again:\n"
                    + commit_listing(ws)
                    + "\nReply with only JSON in this shape: " + JSON_SHAPE
                )
                continue
            grounding = check_grounding(candidate, ws.commits)
            report.grounding = grounding
            notes = candidate
            if grounding.ok:
                log("grounding check passed: every commit cited, no unknown shas")
                break
            log(f"grounding check failed: {grounding.feedback()}")
            # Same session: the model sees its previous draft and our feedback.
            prompt = (
                "Fix your release notes. " + grounding.feedback()
                + "\nThe release commits are:\n" + commit_listing(ws)
                + "\nReply with only the full corrected JSON in this shape: " + JSON_SHAPE
            )
    report.timings["draft_s"] = round(time.monotonic() - t0, 1)

    if notes is None:
        report.tool_calls = list(ws.calls)
        return report
    if report.grounding and not report.grounding.ok:
        notes = drop_ungrounded(notes, ws.commits)
        report.grounding = check_grounding(notes, ws.commits)
        log("kept only grounded items; uncovered commits are listed in the report")
    if not notes.items:
        log("no grounded items left; refusing to write an empty changelog section")
        report.notes = notes
        report.tool_calls = list(ws.calls)
        return report
    notes, promoted = enforce_breaking(notes, ws.commits)
    if promoted:
        log(f"breaking-change guard: promoted {', '.join(promoted)} (commit marks a breaking change)")
    report.promoted_breaking = promoted
    notes = notes.model_copy(update={"version": version})
    report.notes = notes
    report.markdown = render_markdown(notes)
    ws.staged_markdown = report.markdown

    t1 = time.monotonic()
    with Agent(
        name="release-publisher",
        instructions=PUBLISH_INSTRUCTIONS,
        tools=[write_changelog],
        forced_tools=["write_changelog"],
        session_id=session_id + "-publish",
        config_path=config_path,
        model=model,
    ) as publisher:
        result = publisher.run(
            f"Publish release notes for {version} to {ws.changelog_path.name}.",
            timeout_seconds=900,
            approval_callback=approve,
        )
        report.publish_reply = result.text
    report.timings["publish_s"] = round(time.monotonic() - t1, 1)
    report.written = ws.written
    report.tool_calls = list(ws.calls)
    return report
