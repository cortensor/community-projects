"""Real model-backed run. Opt in: RELEASE_MINION_LIVE=1 with OpenMinion configured."""

import os

import pytest

from release_minion import pipeline

pytestmark = pytest.mark.live


@pytest.mark.skipif(os.environ.get("RELEASE_MINION_LIVE") != "1", reason="set RELEASE_MINION_LIVE=1")
def test_end_to_end(demo_repo, tmp_path):
    decisions = []

    def approve(tool_name, args, approval_id):
        decisions.append(tool_name)
        return True

    report = pipeline.run(demo_repo, "v0.2.0", changelog=tmp_path / "CHANGELOG.md", approve=approve,
                          model=os.environ.get("RELEASE_MINION_MODEL"))
    assert report.notes is not None and report.notes.items
    assert report.grounding is not None and not report.grounding.unknown_shas
    assert "list_release_commits" in report.tool_calls
    assert decisions == ["write_changelog"] and report.written
