import os
import subprocess
from pathlib import Path

import pytest

from hallmarked.github import fetch_pr, parse_target
from hallmarked.snapshot import GitError, GitSnapshot

_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    done = subprocess.run(["git", "-C", str(cwd), *args], env=_ENV, capture_output=True, check=True)
    return done.stdout.decode().strip()


@pytest.fixture
def remote(tmp_path):
    """Bare remote with default branch 'trunk' and refs/pull/7/head."""
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q", "-b", "trunk")
    for k, v in (("user.name", "T"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
        git(work, "config", k, v)
    (work / "a.py").write_text("def f():\n    return 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    base = git(work, "rev-parse", "HEAD")
    git(work, "checkout", "-q", "-b", "feature")
    (work / "a.py").write_text("def f():\n    value = compute_total()\n    return value\n")
    git(work, "commit", "-qam", "head")
    head = git(work, "rev-parse", "HEAD")
    git(work, "checkout", "-q", "trunk")
    (work / "other.py").write_text("X = 1\n")  # trunk moves on after the PR forked
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "trunk moves")
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "trunk", str(bare))
    git(work, "push", "-q", str(bare), "trunk")
    git(work, "push", "-q", str(bare), f"{head}:refs/pull/7/head")
    return bare, base, head, work


def test_fetch_pr_returns_pinned_shas(remote, tmp_path):
    bare, base, head, _ = remote
    repo, b, h = fetch_pr(f"file://{bare}", 7, tmp_path / "cache")
    assert (b, h) == (base, head)
    snap = GitSnapshot(repo, b, h)
    assert snap.changed() == {"a.py": [(1, 3)]}


def test_second_call_reuses_cache_and_sees_new_head(remote, tmp_path):
    bare, base, head, work = remote
    cache = tmp_path / "cache"
    repo1, _, h1 = fetch_pr(f"file://{bare}", 7, cache)
    git(work, "checkout", "-q", "feature")
    (work / "a.py").write_text("def f():\n    return 2\n")
    git(work, "commit", "-qam", "more")
    new_head = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", "-f", str(bare), f"{new_head}:refs/pull/7/head")
    repo2, b2, h2 = fetch_pr(f"file://{bare}", 7, cache)
    assert repo2 == repo1 and h1 == head and h2 == new_head and b2 == base


def test_missing_pr_raises(remote, tmp_path):
    bare = remote[0]
    with pytest.raises(GitError):
        fetch_pr(f"file://{bare}", 99, tmp_path / "cache")


@pytest.mark.parametrize("n", [0, -1, True, "7"])
def test_bad_number(remote, tmp_path, n):
    with pytest.raises(ValueError):
        fetch_pr(f"file://{remote[0]}", n, tmp_path / "c")


def test_dash_remote_refused(tmp_path):
    with pytest.raises(ValueError):
        fetch_pr("--upload-pack=evil", 1, tmp_path / "c")


def test_parse_target():
    assert parse_target("a/b#1") == ("https://github.com/a/b", 1)
    assert parse_target("Foo-x/bar_1.py#123") == ("https://github.com/Foo-x/bar_1.py", 123)


@pytest.mark.parametrize("bad", ["a#1", "a/b#x", "a/b#0", "a/b#-1", "a/b#1\n", "a/b", "a/b/c#1",
                                 "-a/b#1x", "./b#1", "a/..#1", "../b#1", "a b/c#1", "", "a/b#01x", "https://github.com/a/b#1"])
def test_parse_target_rejects(bad):
    with pytest.raises(ValueError):
        parse_target(bad)


def test_cache_with_other_origin_refused(remote, tmp_path):
    bare, _, _, work = remote
    other = tmp_path / "other.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "trunk", str(other))
    git(work, "push", "-q", str(other), "trunk")
    git(work, "push", "-q", str(other), "HEAD:refs/pull/7/head")
    cache = tmp_path / "cache"
    fetch_pr(f"file://{bare}", 7, cache)
    with pytest.raises(GitError, match="origin"):
        fetch_pr(f"file://{other}", 7, cache)


def test_cache_git_not_a_directory_refused(remote, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / ".git").write_text("gitdir: /elsewhere\n")
    with pytest.raises(GitError):
        fetch_pr(f"file://{remote[0]}", 7, cache)


def test_base_branch_selects_real_base(remote, tmp_path):
    bare, _, _, work = remote
    git(work, "checkout", "-q", "-b", "release", "trunk~1")
    (work / "rel.py").write_text("R = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "release work")
    rel = git(work, "rev-parse", "HEAD")
    git(work, "checkout", "-q", "-b", "pr8")
    (work / "pr.py").write_text("P = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "pr work")
    head = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", str(bare), "release")
    git(work, "push", "-q", str(bare), f"{head}:refs/pull/8/head")
    _, b, h = fetch_pr(f"file://{bare}", 8, tmp_path / "c1", base_branch="release")
    assert (b, h) == (rel, head)
    _, b2, _ = fetch_pr(f"file://{bare}", 8, tmp_path / "c2")
    assert b2 != rel  # default branch assumed without base_branch


@pytest.mark.parametrize("bad", ["-x", "a..b", "a b", "", "x.lock", "a~1", "@{-1}"])
def test_bad_base_branch(remote, tmp_path, bad):
    with pytest.raises(ValueError):
        fetch_pr(f"file://{remote[0]}", 7, tmp_path / "c", base_branch=bad)


def _config(repo, key):
    done = subprocess.run(["git", "-C", str(repo), "config", "--get", key], env=_ENV, capture_output=True)
    return done.stdout.decode().strip() if done.returncode == 0 else None


def test_fresh_clone_is_a_full_clone(remote, tmp_path):
    repo, _, _ = fetch_pr(f"file://{remote[0]}", 7, tmp_path / "cache")
    assert _config(repo, "remote.origin.promisor") is None
    assert _config(repo, "extensions.partialclone") is None


def test_partial_clone_cache_refused(remote, tmp_path):
    bare = remote[0]
    git(bare, "config", "uploadpack.allowFilter", "true")
    cache = tmp_path / "cache"
    git(tmp_path, "clone", "-q", "--filter=blob:none", "--no-checkout", f"file://{bare}", str(cache))
    assert _config(cache, "remote.origin.promisor") == "true"
    with pytest.raises(GitError, match="partial clone; delete .*cache and retry"):
        fetch_pr(f"file://{bare}", 7, cache)
