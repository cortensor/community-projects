"""The version in pyproject.toml matches the newest CHANGELOG release, RELEASE.md, PROJECTS.yml and STATUS.md."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def test_changelog_newest_release_is_the_package_version() -> None:
    releases = re.findall(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert releases and releases[0] == VERSION


def test_changelog_has_a_link_for_the_release() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"[{VERSION}]: https://github.com/aimanmalib/followthrough/releases/tag/v{VERSION}" in text


def test_release_notes_start_with_the_package_version() -> None:
    headings = re.findall(r"^## v(\d+\.\d+\.\d+) ", (ROOT / "RELEASE.md").read_text(encoding="utf-8"), re.M)
    assert headings and headings[0] == VERSION


def test_projects_and_status_name_the_package_version() -> None:
    assert f"version: v{VERSION}" in (ROOT / "PROJECTS.yml").read_text(encoding="utf-8")
    assert f"**Version:** [{VERSION}]" in (ROOT / "STATUS.md").read_text(encoding="utf-8")


def test_demo_guide_is_linked_from_both_readmes() -> None:
    assert (ROOT / "demo" / "README.md").is_file()
    for name in ("README.md", "README.ms.md"):
        assert "(demo/README.md)" in (ROOT / name).read_text(encoding="utf-8")


PIN = next(
    dep.split("==", 1)[1]
    for dep in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    if dep.startswith("openminion==")
)


def _newest_release_notes() -> str:
    text = (ROOT / "RELEASE.md").read_text(encoding="utf-8")
    sections = re.split(r"^## (?=v\d)", text, flags=re.MULTILINE)
    return sections[1]


def test_newest_release_notes_name_the_pinned_sdk() -> None:
    notes = _newest_release_notes()
    assert f"OpenMinion SDK {PIN} (pinned)" in notes


def test_every_surface_names_the_same_sdk_pin() -> None:
    surfaces = {
        "STATUS.md": f"**OpenMinion:** {PIN} (pinned)",
        "README.md": f"openminion {PIN} (pinned)",
        "README.ms.md": f"OpenMinion dipin pada {PIN}",
        "BUILDING_BLOCKS.md": f"pinned version (openminion {PIN})",
    }
    for name, phrase in surfaces.items():
        assert phrase in (ROOT / name).read_text(encoding="utf-8"), name


JUDGING_CRITERIA = (
    "Working functionality and useful outcome",
    "Meaningful OpenMinion SDK usage",
    "Reproducibility and demo quality",
    "Building-block findings and improvement feedback",
    "Relevance to Cortensor builder workflows",
)


def test_judges_page_gives_each_criterion_evidence_and_a_working_link() -> None:
    text = (ROOT / "JUDGES.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 60
    assert not re.search(r"\b(partly|partial)\b|\bopen\)", text, re.I)
    sections = dict(re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S))
    for criterion in JUDGING_CRITERIA:
        links = re.findall(r"\]\(([^)]+)\)", sections[criterion])
        assert links, criterion
        for target in links:
            if not target.startswith("https://"):
                assert (ROOT / target.split("#", 1)[0]).exists(), (criterion, target)
    for name in ("README.md", "README.ms.md"):
        assert "](JUDGES.md)" in (ROOT / name).read_text(encoding="utf-8")
