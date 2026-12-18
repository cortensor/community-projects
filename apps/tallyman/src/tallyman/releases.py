"""Which published release first contains a fix, and which release came before it."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Callable

from . import github
from .models import IssueCase, MergedPR, Thread

PACKAGE = os.environ.get("TALLYMAN_PACKAGE", "openminion")
FINAL = re.compile(r"^\d+\.\d+\.\d+$")
ACCEPTANCE_HINT = re.compile(
    r"published[ -](package|acceptance|release)|awaiting[ -]release|containing release|after (a|the) (containing|published)"
    r"|release (follow-up|checklist|verification)|installed[ -]release",
    re.I,
)


def vkey(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def cache_dir() -> Path:
    d = Path(os.environ.get("TALLYMAN_CACHE", Path.home() / ".cache" / "tallyman"))
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(maxsize=1)
def pypi_metadata() -> dict:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{PACKAGE}/json", timeout=60) as r:
        return json.loads(r.read())


def released_tags() -> set[str] | None:
    """Versions that have a `v<version>` tag in the source repository (None when git is unavailable)."""
    repo = _git_mirror()
    if repo is None:
        return None
    r = subprocess.run(["git", "-C", str(repo), "tag", "-l", "v*"], capture_output=True, text=True)
    return {t[1:] for t in r.stdout.split()} if r.returncode == 0 else None


@lru_cache(maxsize=1)
def published_versions() -> list[str]:
    """Final versions on PyPI that also carry a source tag, ascending."""
    rel = pypi_metadata()["releases"]
    tags = released_tags()
    vs = [v for v, files in rel.items() if FINAL.match(v) and files and (tags is None or v in tags)]
    return sorted(vs, key=vkey)


def wheel_sha256(version: str) -> str | None:
    files = pypi_metadata()["releases"].get(version) or []
    for f in files:
        if f.get("packagetype") == "bdist_wheel":
            return f["digests"]["sha256"]
    return None


def previous_release(version: str) -> str | None:
    vs = published_versions()
    if version not in vs:
        return None
    i = vs.index(version)
    return vs[i - 1] if i > 0 else None


# --- containment -------------------------------------------------------------

def _git_mirror() -> Path | None:
    if not shutil.which("git"):
        return None
    path = cache_dir() / f"{github.REPO.replace('/', '__')}.git"
    url = f"https://github.com/{github.REPO}.git"
    if not path.exists():
        r = subprocess.run(["git", "clone", "--bare", "--filter=blob:none", "-q", url, str(path)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return None
    return path


_FETCHED = False


def _git_contains(sha: str, version: str) -> bool | None:
    global _FETCHED
    repo = _git_mirror()
    if repo is None:
        return None
    if not _FETCHED:
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--tags", "origin", "+refs/heads/*:refs/heads/*"],
                       capture_output=True, text=True)
        _FETCHED = True
    r = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, f"v{version}"],
                       capture_output=True, text=True)
    if r.returncode in (0, 1):
        return r.returncode == 0
    return None


def _api_contains(sha: str, version: str) -> bool:
    try:
        d = github.get(f"/repos/{github.REPO}/compare/{sha}...v{version}")
    except github.GitHubError as e:
        if "-> 404" in str(e):
            return False
        raise
    return d.get("status") in ("ahead", "identical")


def contains(sha: str, version: str) -> bool:
    via_git = _git_contains(sha, version)
    return via_git if via_git is not None else _api_contains(sha, version)


def first_release_containing(sha: str, versions: list[str] | None = None,
                             contains_fn: Callable[[str, str], bool] = contains) -> str | None:
    versions = versions if versions is not None else published_versions()
    for v in versions:  # ascending; containment is monotonic along the release line
        if contains_fn(sha, v):
            return v
    return None


# --- case ---------------------------------------------------------------------

# What the published wheel is built from: the package source and its metadata. Docs, tests and contributor files
# change the repository and the release tag, but nothing a wheel probe can observe.
WHEEL_SOURCES = (f"src/{PACKAGE}/", "pyproject.toml")
DIFF_FILE = re.compile(r"^diff --git a/\S+ b/(\S+)$", re.M)


def changed_files(diff: str) -> list[str]:
    return sorted(set(DIFF_FILE.findall(diff)))


def files_outside_wheel(case: IssueCase, fetch: Callable[[int], str] = github.pr_diff) -> list[str] | None:
    """The fix's files when none of them ships in the wheel; None when one does or a diff can't be read."""
    files: set[str] = set()
    for pr in case.merged_prs:
        try:
            found = changed_files(fetch(pr.number))
        except github.GitHubError:
            return None
        if not found:
            return None
        files.update(found)
    if not files or any(f.startswith(WHEEL_SOURCES) for f in files):
        return None
    return sorted(files)


def acceptance_note(thread: Thread) -> str:
    maint = [c for c in thread.comments if c.author in github.MAINTAINERS]
    for c in reversed(maint):
        if ACCEPTANCE_HINT.search(c.body):
            return c.body
    return maint[-1].body if maint else thread.body


DELIVERED = re.compile(
    r"(?:merged|delivered|landed)\s+(?:PR\s+)?#(\d+)"
    r"|#(\d+)[^.\n#]{0,60}?\b(?:is|was|has been|have been|are)\s+(?:now\s+|also\s+)?(?:merged|delivered|landed)",
    re.I)


def delivered_pr_numbers(thread: Thread) -> set[int]:
    """PR numbers a maintainer explicitly reports as merged/delivered for this issue."""
    found: set[int] = set()
    for c in thread.comments:
        if c.author in github.MAINTAINERS:
            for a, b in DELIVERED.findall(c.body):
                found.add(int(a or b))
    return found


def case_from(thread: Thread, prs: list[tuple[int, str]], versions: list[str],
              contains_fn: Callable[[str, str], bool] = contains) -> IssueCase:
    named = delivered_pr_numbers(thread)
    if named and any(n in named for n, _ in prs):
        prs = [(n, sha) for n, sha in prs if n in named]
    merged = [MergedPR(number=n, merge_sha=sha, first_release=first_release_containing(sha, versions, contains_fn))
              for n, sha in prs]
    case = IssueCase(number=thread.number, title=thread.title, url=thread.url,
                     acceptance_note=acceptance_note(thread), merged_prs=merged)
    if not merged:
        case.not_shipped_reason = "no merged pull request is linked to this issue"
        return case
    missing = [m.number for m in merged if m.first_release is None]
    if missing:
        case.not_shipped_reason = "merged but in no published release: " + ", ".join(f"#{n}" for n in missing)
        return case
    case.r_fix = max((m.first_release for m in merged if m.first_release), key=vkey)
    case.r_prev = versions[versions.index(case.r_fix) - 1] if versions.index(case.r_fix) > 0 else None
    return case


def build_case(thread: Thread) -> IssueCase:
    return case_from(thread, github.merged_prs(thread.number), published_versions())
