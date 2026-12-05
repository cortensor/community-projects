from datetime import date

from release_minion import gitdata
from release_minion.models import NoteItem, ReleaseNotes
from release_minion.render import prepend_changelog, render_markdown
from release_minion.validate import check_grounding, drop_ungrounded


def _notes(commits, extra=None, skip=0):
    items = [NoteItem(category="feature", text=c.subject, commits=[c.short]) for c in commits[skip:]]
    if extra:
        items.append(NoteItem(category="fix", text="invented", commits=[extra]))
    return ReleaseNotes(version="v0.2.0", summary="Test.", items=items)


def test_grounding_ok(demo_repo):
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    assert check_grounding(_notes(commits), commits).ok


def test_grounding_flags_unknown_and_uncovered(demo_repo):
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    report = check_grounding(_notes(commits, extra="deadbee", skip=1), commits)
    assert report.unknown_shas == ["deadbee"]
    assert [c.sha for c in report.uncovered] == [commits[0].sha]
    assert "deadbee" in report.feedback() and commits[0].short in report.feedback()


def test_short_shas_rejected(demo_repo):
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    notes = ReleaseNotes(version="v", summary="s", items=[NoteItem(category="fix", text="abc", commits=[commits[0].sha[:4]])])
    assert check_grounding(notes, commits).unknown_shas == [commits[0].sha[:4]]


def test_drop_ungrounded(demo_repo):
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    cleaned = drop_ungrounded(_notes(commits, extra="deadbee"), commits)
    assert all(i.text != "invented" for i in cleaned.items)
    assert check_grounding(cleaned, commits).ok


def test_render_orders_categories():
    notes = ReleaseNotes(version="v1", summary="Sum.", items=[
        NoteItem(category="fix", text="Fix a", commits=["aaaaaaa1"]),
        NoteItem(category="breaking", text="Break b", commits=["bbbbbbb"]),
    ])
    md = render_markdown(notes, today=date(2026, 12, 5))
    assert md.startswith("## v1 - 2026-12-05")
    assert md.index("Breaking changes") < md.index("Fixes")
    assert "(`aaaaaaa`)" in md


def test_prepend_changelog_keeps_history():
    out = prepend_changelog("# Changelog\n\n## v0.1.0\n- old\n", "## v0.2.0\n- new\n")
    assert out.index("v0.2.0") < out.index("v0.1.0") and out.startswith("# Changelog")
    assert prepend_changelog("", "## v1\n").startswith("# Changelog\n\n## v1")


def test_category_aliases_normalized():
    item = NoteItem(category="feat", text="Add x", commits=["aaaaaaa"])
    assert item.category == "feature"
    assert NoteItem(category="Refactor", text="Tidy", commits=["aaaaaaa"]).category == "chore"
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        NoteItem(category="banana", text="nope", commits=["aaaaaaa"])


def test_breaking_guard_promotes(demo_repo):
    from release_minion.validate import enforce_breaking, is_breaking
    commits = gitdata.list_commits(demo_repo, "v0.1.0..HEAD")
    breaking = [c for c in commits if is_breaking(c)]
    assert [c.subject for c in breaking] == ["refactor!: rename WEATHER_KEY env var to WEATHER_API_KEY"]
    notes = _notes(commits)
    fixed, promoted = enforce_breaking(notes, commits)
    assert promoted == [breaking[0].short]
    assert [i.category for i in fixed.items if i.commits == [breaking[0].short]] == ["breaking"]
    assert sum(i.category == "breaking" for i in fixed.items) == 1
