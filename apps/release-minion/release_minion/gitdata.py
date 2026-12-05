"""Small, deterministic git helpers. No model involved."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

_SEP = "\x1f"


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str
    author: str
    files_changed: int

    @property
    def short(self) -> str:
        return self.sha[:7]


def _git(repo: Path, *args: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as exc:
        raise GitError(exc.stderr.strip() or str(exc)) from exc
    return out.stdout


def resolve_range(repo: Path, since: str | None, until: str = "HEAD") -> str:
    """Return a git revision range. Default `since` is the latest tag before `until`."""
    if since is None:
        try:
            since = _git(repo, "describe", "--tags", "--abbrev=0", f"{until}^").strip()
        except GitError:
            since = ""
    return f"{since}..{until}" if since else until


def list_commits(repo: Path, rev_range: str, limit: int = 40) -> list[Commit]:
    fmt = _SEP.join(["%H", "%s", "%b", "%an"]) + "\x1e"
    raw = _git(repo, "log", "--no-merges", f"--max-count={limit}", f"--format={fmt}", rev_range)
    commits: list[Commit] = []
    for record in raw.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, subject, body, author = (record.split(_SEP) + ["", "", "", ""])[:4]
        stat = _git(repo, "show", "--format=", "--name-only", sha)
        files = len([line for line in stat.splitlines() if line.strip()])
        commits.append(Commit(sha.strip(), subject.strip(), body.strip(), author.strip(), files))
    return commits


def commit_detail(repo: Path, sha: str, max_chars: int = 1500) -> str:
    """Commit message plus a --stat summary, truncated for small-model context."""
    text = _git(repo, "show", "--stat", "--format=%H%n%s%n%n%b", sha)
    return text if len(text) <= max_chars else text[:max_chars] + "\n...[truncated]"
