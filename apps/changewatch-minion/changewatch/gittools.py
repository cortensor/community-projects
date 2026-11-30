"""Deterministic, read-only Git collection for ChangeWatch.

The plain functions here are the single source of truth for diff facts: the
model never invents diff content. The same functions are also exposed to
OpenMinion agents as ``@tool(min_scope="READ_ONLY", idempotent=True)`` tools
so the coordinator can re-check a fact itself.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from openminion import tool

from .models import ChangeFacts, CommitInfo, FileChange

MAX_DIFF_CHARS_PER_FILE = 4000
MAX_DIFF_CHARS_PER_CLUSTER = 10000

def _git(repo: str, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def is_test_path(path: str) -> bool:
    parts = [p.lower() for p in Path(path).parts]
    name = parts[-1] if parts else ""
    if any(p in ("tests", "test", "__tests__", "spec", "specs") for p in parts[:-1]):
        return True
    stem = name.rsplit(".", 1)[0]
    return (
        stem.startswith("test_")
        or stem.startswith("test-")
        or stem.endswith("_test")
        or stem.endswith("-test")
        or stem.endswith(".test")
        or stem.endswith("_spec")
        or stem.endswith(".spec")
        or stem == "conftest"
    )


def collect_change_facts(repo: str, range_spec: str) -> ChangeFacts:
    """Collect commits and per-file stats for ``base..head`` in ``repo``."""
    if ".." not in range_spec:
        raise ValueError(f"range must look like base..head, got {range_spec!r}")
    base, head = range_spec.split("..", 1)
    repo_path = Path(repo).resolve()

    log_out = _git(repo, "log", "--format=%H%x1f%an%x1f%s", range_spec)
    commits = []
    for line in log_out.splitlines():
        if not line.strip():
            continue
        sha, author, subject = line.split("\x1f", 2)
        commits.append(CommitInfo(sha=sha[:12], author=author, subject=subject))

    status_out = _git(repo, "diff", "--name-status", range_spec)
    status_by_path: dict[str, str] = {}
    for line in status_out.splitlines():
        if not line.strip():
            continue
        fields = line.split("\t")
        code = fields[0]
        path = fields[-1]  # renames report the destination path last
        status_by_path[path] = code[0]

    numstat_out = _git(repo, "diff", "--numstat", range_spec)
    stats_by_path: dict[str, tuple[int, int]] = {}
    for line in numstat_out.splitlines():
        if not line.strip():
            continue
        add, delete, path = line.split("\t", 2)
        stats_by_path[path] = (
            int(add) if add.isdigit() else 0,
            int(delete) if delete.isdigit() else 0,
        )

    files = []
    for path in sorted(status_by_path):
        additions, deletions = stats_by_path.get(path, (0, 0))
        files.append(
            FileChange(
                path=path,
                status=status_by_path[path],
                additions=additions,
                deletions=deletions,
                is_test=is_test_path(path),
            )
        )

    return ChangeFacts(
        repo=str(repo_path),
        repo_name=repo_path.name,
        range=range_spec,
        base=base,
        head=head,
        commits=commits,
        files=files,
    )


def file_diff(repo: str, range_spec: str, path: str) -> str:
    """Unified diff for one file, capped so prompts stay bounded."""
    out = _git(repo, "diff", range_spec, "--", path)
    if len(out) > MAX_DIFF_CHARS_PER_FILE:
        out = out[:MAX_DIFF_CHARS_PER_FILE] + "\n... [diff truncated by ChangeWatch]\n"
    return out


# --- OpenMinion tool wrappers -------------------------------------------------
# The wrappers resolve repo/range from module state set by the pipeline, so an
# agent can only ever inspect the repository the operator pointed ChangeWatch
# at — never an arbitrary path of the model's choosing.

_CONTEXT: dict[str, str] = {}


def set_tool_context(repo: str, range_spec: str) -> None:
    _CONTEXT["repo"] = repo
    _CONTEXT["range"] = range_spec


@tool(min_scope="READ_ONLY", idempotent=True)
def get_change_summary() -> str:
    """Return the commit list and per-file stats for the analysed range."""
    facts = collect_change_facts(_CONTEXT["repo"], _CONTEXT["range"])
    lines = [
        f"repo={facts.repo_name} range={facts.range} commits={len(facts.commits)}",
    ]
    for c in facts.commits:
        lines.append(f"commit {c.sha} {c.author}: {c.subject}")
    for f in facts.files:
        lines.append(
            f"file {f.status} {f.path} +{f.additions} -{f.deletions}"
            + (" [test]" if f.is_test else "")
        )
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def get_file_diff(path: str) -> str:
    """Return the unified diff for one changed file in the analysed range."""
    return file_diff(_CONTEXT["repo"], _CONTEXT["range"], path)
