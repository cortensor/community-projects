from firstbad.sources import changelog_candidates, changes_between, sections, versions_mentioned

MD = """# Changelog

## Unreleased
- wip

## 2.1.0 (2024-03-01)
- Fix the empty total.

## 2.0.1
- Typo.

## 2.0.0
- Big change.
"""

DATED = """## Current package line - 2026-10-14
- Surface provider failures.

## Current package line - 2026-10-12
- Older.

## 0.1 - 2026-10-05
- First.
"""

RST = """Changes
=======

3.1
---
- Fixed it.

3.0
---
- Broke it.
"""


def test_sections_markdown_and_rst():
    assert [t for t, _ in sections(MD)][:3] == ["Changelog", "Unreleased", "2.1.0 (2024-03-01)"]
    assert [t for t, _ in sections(RST)] == ["Changes", "3.1", "3.0"]


def test_changes_between_by_version():
    out = changes_between(MD, "2.0.0", "2.1.0")
    assert "Fix the empty total" in out and "Typo" in out and "Big change" not in out
    assert "Fixed it" in changes_between(RST, "3.0", "3.1")


def test_changes_between_by_date_when_headings_are_dates():
    out = changes_between(
        DATED,
        "0.1.4",
        "0.1.5",
        before_date="2026-10-12T13:25:01Z",
        after_date="2026-10-14T22:56:08Z",
    )
    assert "Surface provider failures" in out and "Older" not in out


def test_versions_mentioned():
    text = "Seen on openminion 0.1.24 and 0.1.25, worked in v0.1.3; python 3.11"
    assert versions_mentioned(text, ["0.1.3", "0.1.24", "0.1.25"]) == ["0.1.25", "0.1.24", "0.1.3"]


def test_changelog_candidates():
    urls = changelog_candidates(
        {
            "Changelog": "https://github.com/o/r/blob/main/CHANGELOG.md",
            "Repository": "https://github.com/o/r",
        }
    )
    assert urls[0] == "https://raw.githubusercontent.com/o/r/main/CHANGELOG.md"
    assert "https://raw.githubusercontent.com/o/r/HEAD/CHANGES.md" in urls
