from release_minion import gitdata


def test_resolve_range_defaults_to_latest_tag(demo_repo):
    assert gitdata.resolve_range(demo_repo, None) == "v0.1.0..HEAD"


def test_list_commits_reads_range(demo_repo):
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    assert len(commits) == 7
    assert commits[0].subject == "chore: run tests in CI"
    breaking = [c for c in commits if c.subject.startswith("refactor!")][0]
    assert "BREAKING CHANGE" in breaking.body
    assert all(c.files_changed == 1 for c in commits)


def test_commit_detail_truncates(demo_repo):
    sha = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")[0].sha
    assert len(gitdata.commit_detail(demo_repo, sha, max_chars=40)) <= 40 + len("\n...[truncated]")
