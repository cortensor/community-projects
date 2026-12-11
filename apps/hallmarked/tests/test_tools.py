from hallmarked import tools
from hallmarked.tools import (
    MAX_DIFF_CHARS, MAX_LINES, build_agent_tools, list_changed_files, read_diff,
    read_file_lines, symbol_exists,
)


def test_list_changed_files(snap):
    out = list_changed_files(snap)
    assert [e["path"] for e in out] == sorted(e["path"] for e in out)
    entry = next(e for e in out if e["path"] == "a.py")
    assert entry["ranges"] and all(isinstance(r, list) and len(r) == 2 for r in entry["ranges"])
    assert entry["ranges"][0][0] <= 2 <= entry["ranges"][0][1]


def test_read_file_lines_normal(snap):
    out = read_file_lines(snap, "a.py", 1, 2)
    assert out == {"path": "a.py", "start": 1, "end": 2,
                   "lines": ["1: def f():", "2:     value = compute_total()"]}


def test_read_file_lines_unsafe_and_missing(snap):
    for bad in ("../x", "/etc/passwd", "nope.py"):
        out = read_file_lines(snap, bad, 1, 2)
        assert "error" in out and "lines" not in out


def test_read_file_lines_caps_at_200(tmp_path, make_repo):
    from hallmarked.snapshot import GitSnapshot
    big = "".join(f"line{i}\n" for i in range(1, 501))
    s = GitSnapshot(*make_repo({"x.txt": "a\n"}, {"x.txt": big}))
    out = read_file_lines(s, "x.txt", 1, 500)
    assert len(out["lines"]) == MAX_LINES == 200
    assert out["end"] == 200 and out["lines"][-1] == "200: line200"
    tail = read_file_lines(s, "x.txt", 495, 900)
    assert tail["end"] == 500 and len(tail["lines"]) == 6


def test_read_diff_section_and_unknown(snap):
    section = read_diff(snap, "a.py")
    assert section.startswith("diff --git a/a.py b/a.py")
    assert "compute_total" in section and "crlf.txt" not in section
    assert read_diff(snap, "nope.py") == "no diff section for nope.py"


def test_read_diff_truncates(make_repo):
    from hallmarked.snapshot import GitSnapshot
    big = "".join(f"line number {i}\n" for i in range(3000))
    s = GitSnapshot(*make_repo({"x.txt": "a\n"}, {"x.txt": big}))
    out = read_diff(s, "x.txt")
    assert len(out) <= MAX_DIFF_CHARS == 12000
    assert "truncated" in out.splitlines()[-1]


def test_symbol_exists(snap):
    assert symbol_exists(snap, "compute_total") is True
    assert symbol_exists(snap, "not_a_symbol") is False


def test_build_agent_tools_names(snap):
    built = build_agent_tools(snap)
    assert len(built) == 4 and all(callable(t) for t in built)
    names = {t.tool_decl.name for t in built}
    assert names == {"snapshot.list_changed_files", "snapshot.read_file_lines",
                     "snapshot.read_diff", "snapshot.symbol_exists"}
    by = {t.tool_decl.name: t for t in built}
    assert by["snapshot.symbol_exists"](name="compute_total") is True
    assert by["snapshot.read_file_lines"](path="a.py", start=1, end=1)["lines"] == ["1: def f():"]
    assert all(t.tool_decl.min_scope == "READ_ONLY" and t.tool_decl.idempotent for t in built)
    assert tools  # module import stays lazy for openminion


def _repo(make_repo, base, head):
    from hallmarked.snapshot import GitSnapshot
    return GitSnapshot(*make_repo(base, head))


def test_read_diff_pure_rename(make_repo):
    body = "".join(f"row {i}\n" for i in range(30))
    s = _repo(make_repo, {"old.py": body}, {"old.py": None, "new.py": body})
    out = read_diff(s, "new.py")
    assert "rename to new.py" in out and out.startswith("diff --git a/old.py b/new.py")


def test_read_diff_rename_with_edits(make_repo):
    body = "".join(f"row {i}\n" for i in range(30))
    s = _repo(make_repo, {"old.py": body}, {"old.py": None, "new.py": body.replace("row 5\n", "row five\n")})
    assert "new.py" in s.changed()
    out = read_diff(s, "new.py")
    assert out.startswith("diff --git a/old.py b/new.py") and "+row five" in out


def test_read_diff_prefix_path_not_mixed(make_repo):
    s = _repo(make_repo, {"a.py": "x = 1\n", "a.py.bak": "y = 1\n"},
              {"a.py": "x = 2\n", "a.py.bak": "y = 2\n"})
    out = read_diff(s, "a.py")
    assert "+x = 2" in out and "a.py.bak" not in out and "y = 2" not in out


def test_read_diff_unknown_and_unsafe_messages(snap):
    assert read_diff(snap, "nope.py") == "no diff section for nope.py"
    assert read_diff(snap, "../x").startswith("no diff section")


def test_read_file_lines_symlink_and_odd_ranges(tmp_path):
    import subprocess
    from hallmarked.snapshot import GitSnapshot
    from conftest import _git
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    for k, v in (("user.name", "T"), ("user.email", "t@x.invalid"), ("commit.gpgsign", "false")):
        _git(repo, "config", k, v)
    (repo / "t.txt").write_text("secret\n")
    _git(repo, "add", "-A"); _git(repo, "commit", "-q", "-m", "b")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "link").symlink_to("t.txt")
    _git(repo, "add", "-A"); _git(repo, "commit", "-q", "-m", "h")
    s = GitSnapshot(repo, base, _git(repo, "rev-parse", "HEAD"))
    assert read_file_lines(s, "link", 1, 5)["lines"] == ["1: t.txt"]
    for a, b in ((-5, 3), (1, 10**30), (10**30, 10**31), (5, 1), (0, 0)):
        out = read_file_lines(s, "t.txt", a, b)
        assert "path" in out and len(out["lines"]) <= 200
