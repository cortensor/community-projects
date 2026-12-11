import pytest
from conftest import BASE, HEAD

from hallmarked.snapshot import GitSnapshot, is_safe_path, parse_changed, patch_paths



def test_shas_and_tree(make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    assert snap.base_sha == base and snap.head_sha == head
    assert snap.repo_dir == repo
    assert snap.tree() == frozenset({"a.py", "keep.py", "crlf.txt", "blob.bin"})


def test_read_lines(make_repo):
    snap = GitSnapshot(*make_repo(BASE, HEAD))
    assert snap.read_lines("a.py")[1] == "    value = compute_total()"
    assert snap.read_lines("crlf.txt") == ["first line", "second line"]
    assert snap.read_lines("blob.bin") is not None          # no crash on non-UTF-8
    assert snap.read_lines("missing.py") is None
    assert snap.read_lines("../outside") is None
    assert snap.read_lines("/etc/passwd") is None


def test_changed_ranges(make_repo):
    snap = GitSnapshot(*make_repo(BASE, HEAD))
    assert snap.changed()["a.py"] == [(1, 3)]
    assert "keep.py" not in snap.changed()


def test_identifiers(make_repo):
    ids = GitSnapshot(*make_repo(BASE, HEAD)).identifiers()
    assert {"compute_total", "KEEP", "value"} <= ids and "not_there" not in ids


def test_patch_applies(make_repo):
    snap = GitSnapshot(*make_repo(BASE, HEAD))
    good = ("--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-KEEP = 1\n+KEEP = 2\n")
    bad = good.replace("-KEEP = 1", "-KEEP = 9")
    assert snap.patch_applies(good) is True and snap.patch_applies(bad) is False
    assert patch_paths(good) == ["keep.py"]


def test_patch_applies_never_raises_on_garbage(make_repo):
    snap = GitSnapshot(*make_repo(BASE, HEAD))
    assert snap.patch_applies("") is False
    assert snap.patch_applies("not a patch at all\x00\xff") is False
    assert snap.patch_applies("--- a/../x\n+++ b/../x\n@@ -1 +1 @@\n-a\n+b\n") is False


@pytest.mark.parametrize("p", ["", "/abs", "a/../b", "..", "a\\b", "a\x00b", "a\nb", "a\rb", "a\x7fb", "a\x1fb"])
def test_unsafe_paths(p):
    assert is_safe_path(p) is False


def test_safe_paths():
    assert is_safe_path("a.py") and is_safe_path("src/pkg/m.py") and is_safe_path("..foo/x")


def test_parse_changed_variants():
    diff = (
        "diff --git a/n.py b/n.py\nnew file mode 100644\n--- /dev/null\n+++ b/n.py\n"
        "@@ -0,0 +1,2 @@\n+x\n+y\n"
        "diff --git a/gone.py b/gone.py\ndeleted file mode 100644\n--- a/gone.py\n+++ /dev/null\n"
        "@@ -1,2 +0,0 @@\n-x\n-y\n"
        "diff --git a/o.py b/o.py\n--- a/o.py\n+++ b/o.py\n"
        "@@ -1 +1 @@\n-a\n+b\n"
        "@@ -10,3 +10,0 @@\n-p\n-q\n-r\n"
        "@@ -20,0 +21,4 @@ def ctx():\n+1\n+2\n+3\n+4\n"
        "diff --git a/bin.dat b/bin.dat\nindex 1..2 100644\nBinary files a/bin.dat and b/bin.dat differ\n"
        "diff --git a/old.py b/new name.py\nsimilarity index 90%\nrename from old.py\nrename to new name.py\n"
        "--- a/old.py\n+++ b/new name.py\t\n@@ -5,2 +5,2 @@\n-q\n--- looks like header\n+r\n+++ also content\n"
    )
    got = parse_changed(diff)
    assert got["n.py"] == [(1, 2)]
    assert "gone.py" not in got and "bin.dat" not in got
    assert got["o.py"] == [(1, 1), (21, 24)]
    assert got["new name.py"] == [(5, 6)]


def test_parse_changed_quoted_path():
    diff = '--- a/"x"\n+++ "b/we\\tird.py"\n@@ -1 +1 @@\n-a\n+b\n'
    assert parse_changed(diff) == {"we\tird.py": [(1, 1)]}


def test_changed_real_rename_and_delete(make_repo):
    base = {"old.py": "a\nb\nc\nd\ne\nf\n", "gone.py": "x\n"}
    head = {"old.py": None, "new.py": "a\nb\nc\nd\ne\nF\n", "gone.py": None}
    snap = GitSnapshot(*make_repo(base, head))
    ch = snap.changed()
    assert "gone.py" not in ch and "old.py" not in ch
    assert ch["new.py"] == [(3, 6)]


def test_patch_applies_with_escaping_symlinks(make_repo, tmp_path):
    import os
    repo, base, head = make_repo(BASE, HEAD)
    # commit symlinks pointing outside the tree
    os.symlink("/etc/passwd", repo / "abs_ln")
    os.symlink("../../outside", repo / "rel_ln")
    import subprocess
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("add", "-A"); run("commit", "-q", "-m", "links")
    head2 = run("rev-parse", "HEAD").stdout.decode().strip()
    snap = GitSnapshot(repo, base, head2)
    good = "--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-KEEP = 1\n+KEEP = 2\n"
    assert snap.patch_applies(good) is True
    assert snap.patch_applies(good.replace("-KEEP = 1", "-KEEP = 9")) is False


def test_read_lines_gitlink_returns_none(make_repo):
    import subprocess
    repo, base, head = make_repo(BASE, HEAD)
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("update-index", "--add", "--cacheinfo", f"160000,{head},sub")
    run("commit", "-q", "-m", "gitlink")
    head2 = run("rev-parse", "HEAD").stdout.decode().strip()
    snap = GitSnapshot(repo, base, head2)
    assert "sub" not in snap.tree() and snap.read_lines("sub") is None
    assert "a.py" in snap.tree()


def test_tree_skips_undecodable_names_and_keeps_symlinks(make_repo):
    import subprocess
    repo, base, head = make_repo(BASE, HEAD)
    run = lambda *a, **k: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, **k)
    blob = run("hash-object", "-w", "--stdin", input=b"x\n").stdout.decode().strip()
    run("update-index", "--add", "--cacheinfo", f"100644,{blob},ok.txt")
    run("update-index", "--add", "--cacheinfo", f"120000,{blob},link")
    run("commit", "-q", "-m", "more")
    head2 = run("rev-parse", "HEAD").stdout.decode().strip()
    snap = GitSnapshot(repo, base, head2)
    assert {"ok.txt", "link"} <= snap.tree()
    raw = b"100644 blob " + blob.encode() + b"\tbad\xff.txt\0"
    run("update-index", "--add", "-z", "--index-info", input=raw)
    run("commit", "-q", "-m", "bad")
    snap3 = GitSnapshot(repo, base, run("rev-parse", "HEAD").stdout.decode().strip())
    assert not any("\ufffd" in p or "bad" in p for p in snap3.tree())


def test_diff_prefix_config_cannot_empty_changed(make_repo):
    import subprocess
    repo, base, head = make_repo(BASE, HEAD)
    for k, v in (("diff.srcPrefix", ""), ("diff.dstPrefix", "")):
        subprocess.run(["git", "-C", str(repo), "config", k, v], check=True)
    assert GitSnapshot(repo, base, head).changed()["a.py"] == [(1, 3)]


def test_git_user_config_cannot_change_results(make_repo, tmp_path, monkeypatch):
    repo, base, head = make_repo(BASE, HEAD)
    clean = GitSnapshot(repo, base, head)
    expect_changed, expect_diff = clean.changed(), clean.diff
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[apply]\n\twhitespace = error\n[diff]\n\tnoprefix = true\n\trenames = false\n"
                   "\talgorithm = patience\n\tinterHunkContext = 5\n[core]\n\twhitespace = trailing-space\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(cfg))
    snap = GitSnapshot(repo, base, head)
    assert snap.diff == expect_diff and snap.changed() == expect_changed
    patch = "--- a/keep.py\n+++ b/keep.py\n@@ -1 +1,2 @@\n KEEP = 1\n+X = 1   \n"
    assert snap.patch_applies(patch) is True


def test_changed_and_identifiers_are_cached_and_not_mutable_through_callers(snap):
    first = snap.identifiers()
    assert snap.identifiers() is first
    ch = snap.changed()
    ch["a.py"].append((99, 100)); ch.pop("a.py")
    assert snap.changed()["a.py"] == [(1, 3)]


def test_repo_owned_by_another_user_is_readable(make_repo, monkeypatch):
    # git's own test hook makes every repo look owned by someone else ("dubious ownership").
    repo, base, head = make_repo(BASE, HEAD)
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    snap = GitSnapshot(repo, base, head)
    assert snap.head_sha == head
    assert snap.read_lines("a.py")[1] == "    value = compute_total()"
    assert snap.changed()["a.py"] == [(1, 3)]
    assert "compute_total" in snap.identifiers()
    good = "--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-KEEP = 1\n+KEEP = 2\n"
    assert snap.patch_applies(good) is True


def test_repo_owned_by_another_user_works_from_a_subfolder(make_repo, tmp_path, monkeypatch):
    repo, base, head = make_repo(BASE, HEAD)
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    sub = repo / "sub"
    sub.mkdir()
    # Pointing at a subfolder still resolves to the same repository and must work.
    assert GitSnapshot(sub, base, head).head_sha == head


def test_git_env_disables_lazy_fetch():
    from hallmarked.snapshot import _git_env
    assert _git_env()["GIT_NO_LAZY_FETCH"] == "1"
