"""OpenMinion tools exposed to the model.

Read tools are declared READ_ONLY so the default action policy runs them
without a prompt. `write_changelog` is a plain write (WRITE_SAFE, unknown
reversibility), so OpenMinion's policy pauses and asks the operator through the
turn's approval_callback before it runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from openminion import tool

from . import gitdata
from .render import prepend_changelog


@dataclass
class Workspace:
    repo: Path
    rev_range: str
    commits: list[gitdata.Commit] = field(default_factory=list)
    staged_markdown: str | None = None
    changelog_path: Path | None = None
    written: bool = False
    calls: list[str] = field(default_factory=list)


_WS: Workspace | None = None


def bind(ws: Workspace) -> None:
    global _WS
    _WS = ws


def _ws() -> Workspace:
    if _WS is None:
        raise RuntimeError("release_minion.tools.bind() was not called")
    return _WS


def commit_listing(ws: Workspace) -> str:
    if not ws.commits:
        ws.commits = gitdata.list_commits(ws.repo, ws.rev_range)
    if not ws.commits:
        return f"No commits in range {ws.rev_range}."
    lines = [f"Range {ws.rev_range}: {len(ws.commits)} commits"]
    lines += [f"{c.short} | {c.files_changed} files | {c.subject}" for c in ws.commits]
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def list_release_commits() -> str:
    """List the commits in the release range, one per line: short sha | files changed | subject."""
    ws = _ws()
    ws.calls.append("list_release_commits")
    return commit_listing(ws)


@tool(min_scope="READ_ONLY", idempotent=True)
def show_commit(sha: str) -> str:
    """Show one commit's full message and file stats. Use it when a subject line is unclear."""
    ws = _ws()
    ws.calls.append(f"show_commit:{sha}")
    known = [c for c in ws.commits if c.sha.startswith(sha.strip())] if len(sha.strip()) >= 7 else []
    if not known:
        return f"Unknown commit {sha!r}; only commits from list_release_commits are allowed."
    return gitdata.commit_detail(ws.repo, known[0].sha)


@tool()
def write_changelog() -> str:
    """Write the staged, validated release notes to CHANGELOG.md. Requires operator approval."""
    ws = _ws()
    ws.calls.append("write_changelog")
    if ws.staged_markdown is None or ws.changelog_path is None:
        return "Nothing is staged; draft and validate notes first."
    path = ws.changelog_path
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(prepend_changelog(existing, ws.staged_markdown), encoding="utf-8")
    ws.written = True
    return f"Wrote {len(ws.staged_markdown.splitlines())} lines to {path.name}."
