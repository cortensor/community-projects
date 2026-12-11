"""Fetch a GitHub pull request into a local cache using system git only."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from hallmarked.snapshot import GitError, _git_env

_TARGET_RE = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)#([1-9][0-9]*)")
_SHA_RE = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")


def parse_target(text: str) -> tuple[str, int]:
    """'owner/repo#123' -> ('https://github.com/owner/repo', 123); ValueError otherwise."""
    m = _TARGET_RE.fullmatch(text) if isinstance(text, str) else None
    if m is None:
        raise ValueError(f"expected owner/repo#number, got {text!r}")
    owner, repo, number = m.groups()
    if owner in (".", "..") or repo in (".", ".."):
        raise ValueError(f"expected owner/repo#number, got {text!r}")
    return f"https://github.com/{owner}/{repo}", int(number)


def _git(args: list[str], cwd: Path | None = None) -> str:
    argv = ["git"]
    if cwd is not None:
        argv += ["-C", str(cwd), "-c", f"safe.directory={cwd.resolve().as_posix()}"]
    done = subprocess.run([*argv, *args], capture_output=True, check=False, env=_git_env(
        GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS=""))
    if done.returncode != 0:
        err = done.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git {' '.join(args[:2])} failed ({done.returncode}): {err}")
    return done.stdout.decode("utf-8", errors="replace")


def _default_branch_ref(remote_url: str) -> str:
    out = _git(["ls-remote", "--symref", "--", remote_url, "HEAD"])
    for line in out.splitlines():
        m = re.fullmatch(r"ref: (refs/heads/\S+)\tHEAD", line)
        if m:
            return m.group(1)
    raise GitError(f"remote {remote_url!r} did not report a default branch")


def _checked_branch(name: str) -> str:
    if not isinstance(name, str) or not name or name.startswith("-"):
        raise ValueError(f"invalid base branch {name!r}")
    try:
        expanded = _git(["check-ref-format", "--branch", name]).strip()
    except GitError as exc:
        raise ValueError(f"invalid base branch {name!r}") from exc
    if expanded != name:
        raise ValueError(f"invalid base branch {name!r}")
    return name


def _config_value(repo: Path, key: str) -> str | None:
    try:
        return _git(["config", "--get", key], cwd=repo).strip()
    except GitError:  # exit 1: key not set
        return None


def _is_partial(repo: Path) -> bool:
    """A partial clone fetches missing blobs lazily, mid-review; the cache must be a full clone."""
    promisor = _config_value(repo, "remote.origin.promisor")
    return (promisor or "").lower() in ("true", "yes", "on", "1") or bool(_config_value(repo, "extensions.partialclone"))


def fetch_pr(remote_url: str, number: int, cache_dir: Path,
             base_branch: str | None = None) -> tuple[Path, str, str]:
    """Clone (or reuse) `cache_dir`, fetch the PR head and the base branch, and return
    (repo_dir, base_sha, head_sha) where base_sha is their merge-base. The cache is a full
    clone; a cache made as a partial clone is refused (GitError) rather than fetched lazily.

    Without `base_branch` the remote's default branch is assumed to be the PR's base; for a
    PR into another branch (release, stacked) pass that branch's name, or the reviewed diff
    will include commits that are not part of the PR. A reused cache must have been cloned
    from the same `remote_url`, otherwise GitError."""
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise ValueError(f"pull request number must be a positive integer, got {number!r}")
    if not isinstance(remote_url, str) or not remote_url or remote_url.startswith("-"):
        raise ValueError("remote_url must be a non-empty URL not starting with '-'")
    repo = Path(cache_dir)
    branch = _checked_branch(base_branch) if base_branch is not None else None
    default_ref = f"refs/heads/{branch}" if branch else _default_branch_ref(remote_url)
    dot_git = repo / ".git"
    if dot_git.is_symlink() or (dot_git.exists() and not dot_git.is_dir()):
        raise GitError(f"{dot_git} is not a plain directory")
    if dot_git.exists():
        origin = _git(["config", "--get", "remote.origin.url"], cwd=repo).strip()
        if origin != remote_url:
            raise GitError(f"cache {repo} has origin {origin!r}, not {remote_url!r}")
        if _is_partial(repo):
            raise GitError(f"cache was cloned as a partial clone; delete {repo} and retry")
    else:
        repo.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--no-checkout", "--", remote_url, str(repo)])
    pr_ref, base_ref = f"refs/hallmarked/pr-{number}", "refs/hallmarked/base"
    _git(["fetch", "--no-tags", "--force", "--", remote_url,
          f"+refs/pull/{number}/head:{pr_ref}", f"+{default_ref}:{base_ref}"], cwd=repo)
    head = _git(["rev-parse", "--verify", f"{pr_ref}^{{commit}}"], cwd=repo).strip()
    base_tip = _git(["rev-parse", "--verify", f"{base_ref}^{{commit}}"], cwd=repo).strip()
    base = _git(["merge-base", base_tip, head], cwd=repo).strip()
    if not (_SHA_RE.fullmatch(head) and _SHA_RE.fullmatch(base)):
        raise GitError("git returned an unexpected object id")
    return repo, base, head
