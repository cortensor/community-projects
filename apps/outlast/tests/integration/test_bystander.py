"""The bystander helper gives the same answer whatever the calling process has exported."""

from __future__ import annotations

from outlast.testing.bystander import a2actl_agents_list


def test_bystander_ignores_the_callers_openminion_home(tmp_path, monkeypatch):
    """With OPENMINION_HOME set, a2actl refuses a state path outside that home. A test
    fixture exporting it once made three tests fail only when the whole suite ran."""
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "some-other-home"))
    listed = a2actl_agents_list(tmp_path / "a2a.db", stale=3)
    assert listed.returncode == 0, listed.stdout + listed.stderr
