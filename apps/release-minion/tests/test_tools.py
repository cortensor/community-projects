from release_minion import gitdata, tools


def _ws(repo, tmp_path):
    ws = tools.Workspace(repo=repo, rev_range="v0.1.0..HEAD", changelog_path=tmp_path / "CHANGELOG.md")
    tools.bind(ws)
    return ws


def test_tools_are_openminion_tools():
    for fn in (tools.list_release_commits, tools.show_commit, tools.write_changelog):
        assert getattr(fn, "tool_decl", None) is not None
        assert callable(getattr(fn, "tool_family_spec", None))


def test_list_and_show(demo_repo, tmp_path):
    ws = _ws(demo_repo, tmp_path)
    listing = tools.list_release_commits()
    assert "7 commits" in listing and "fix: crash when city name is empty" in listing
    sha = ws.commits[2].short
    assert ws.commits[2].subject in tools.show_commit(sha)
    assert "Unknown commit" in tools.show_commit("0000000")
    assert "Unknown commit" in tools.show_commit("abc")


def test_write_requires_staged_then_writes(demo_repo, tmp_path):
    ws = _ws(demo_repo, tmp_path)
    assert "Nothing is staged" in tools.write_changelog()
    ws.staged_markdown = "## v0.2.0 - 2026-12-05\n\nSum.\n"
    assert "Wrote" in tools.write_changelog()
    assert (tmp_path / "CHANGELOG.md").read_text().startswith("# Changelog\n\n## v0.2.0")
    assert ws.written
