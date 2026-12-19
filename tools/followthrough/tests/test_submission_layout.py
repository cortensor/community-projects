"""The project folder carries what cortensor/community-projects asks of every project.

That repository's README asks each project for README.md, STATUS.md, RELEASE.md, an MIT licence and a
PROJECTS.yml entry; its `tools/hello-world-tool/PROJECTS.yml` template uses the keys checked below. The
check is on shape only, so a later version or tag change does not break it.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_KEYS = ["name", "category", "owner", "collaborators", "status", "created", "version", "tags"]


def _top_level_keys(text: str) -> list[str]:
    keys = []
    for line in text.splitlines():
        match = re.match(r"^(?:- |  )([a-z_]+):", line)
        if match:
            keys.append(match.group(1))
    return keys


def test_projects_entry_has_the_template_keys_in_order() -> None:
    text = (ROOT / "PROJECTS.yml").read_text(encoding="utf-8")
    assert text.startswith("- name: ")
    assert _top_level_keys(text) == TEMPLATE_KEYS


def test_projects_entry_values_have_the_template_shape() -> None:
    text = (ROOT / "PROJECTS.yml").read_text(encoding="utf-8")
    assert re.search(r"^  category: (apps|tools|infras)$", text, re.M)
    assert re.search(r'^  owner: "@[A-Za-z0-9-]+"$', text, re.M)
    assert re.search(r'^    - "@[A-Za-z0-9-]+"$', text, re.M)
    assert re.search(r"^  created: \d{4}-\d{2}-\d{2}$", text, re.M)
    assert re.search(r"^  version: v\d+\.\d+\.\d+$", text, re.M)
    assert re.search(r"^  tags: \[[a-z0-9-]+(, [a-z0-9-]+)*\]$", text, re.M)


def test_required_project_files_exist() -> None:
    for name in ("README.md", "STATUS.md", "RELEASE.md", "LICENSE"):
        assert (ROOT / name).is_file(), name
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


VIDEO_STATE_DOCS = ("README.md", "README.ms.md", "STATUS.md", "docs/TEST-RESULTS.md")
JUDGE_HEADINGS = {"README.md": "## Judges in 2 minutes", "README.ms.md": "## Juri dalam 2 minit"}


def _landing() -> dict:
    import tomllib

    return tomllib.loads((ROOT / "config/pages.toml").read_text(encoding="utf-8"))["landing"]


def test_published_video_is_the_first_judge_item_and_no_document_calls_it_unpublished() -> None:
    """The video address lives in config/pages.toml; both READMEs open the judge block with it and its length."""
    land = _landing()
    url, seconds = land["video_url"], int(land["video_seconds"])
    assert re.match(r"^https://(www\.)?(youtu\.be/|youtube\.com/watch\?v=)[\w-]{11}$", url)
    assert 60 <= seconds <= 300  # the rules ask for 1 to 5 minutes
    for name, heading in JUDGE_HEADINGS.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        block = text.split(heading, 1)[1].lstrip("\n")
        first = block.splitlines()[0]
        assert first.startswith("- ▶︎ ") and url in first and f"{seconds} s" in first, (name, first)
    for name in VIDEO_STATE_DOCS:
        text = (ROOT / name).read_text(encoding="utf-8")
        for stale in ("video is not published", "not published yet", "belum diterbitkan"):
            assert stale not in text, (name, stale)
