"""Unit tests for non-destructive unified diff generation."""

from driftguard.domain.patch_formatter import build_unified_diff


def test_builds_clean_git_unified_diff() -> None:
    original = "Run `samplecli inspect demo --unknown-flag`.\n"
    updated = "Run `samplecli inspect --name demo`.\n"
    diff = build_unified_diff("docs/quickstart.md", original, updated)
    assert "--- a/docs/quickstart.md" in diff
    assert "+++ b/docs/quickstart.md" in diff
    assert "-Run `samplecli inspect demo --unknown-flag`." in diff
    assert "+Run `samplecli inspect --name demo`." in diff
    assert build_unified_diff("docs/quickstart.md", original, original) == ""
