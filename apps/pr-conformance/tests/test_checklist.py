"""Unit tests for the deterministic checklist. No network, no model."""

from __future__ import annotations

from pr_conformance.checklist import check_snapshot, detect_app_dir

APP = "apps/demo-agent"

FULL_FILES = {
    f"{APP}/README.md": "# Demo\n\n## Setup\n\npip install -e .\n\n## Usage\n\nrun it\n",
    f"{APP}/BUILDING_BLOCKS_TESTED.md": "Used the tool decorator, sessions, typed output and approvals. " * 4,
    f"{APP}/WHAT_WE_LEARNED.md": "The setup command writes config but does not prove access. " * 4,
    f"{APP}/pyproject.toml": 'dependencies = ["openminion==0.1.26"]',
    f"{APP}/src/demo/agent.py": "from openminion.api import Agent\nagent = Agent(instructions='x')\n",
    f"{APP}/tests/test_agent.py": "def test_ok():\n    assert True\n",
    f"{APP}/PROJECTS.yml": "apps:\n  - slug: demo\n",
    f"{APP}/LICENSE": "MIT",
}
NAMES = list(FULL_FILES) + [f"{APP}/.gitignore"]
FULL_FILES[f"{APP}/README.md"] += "\nDemo: https://youtu.be/abcdef\n"


def test_detect_app_dir_picks_the_dominant_directory():
    names = ["apps/alpha/README.md", "apps/alpha/src/x.py", "apps/beta/README.md"]
    assert detect_app_dir(names) == "apps/alpha"
    assert detect_app_dir(["README.md"]) is None


def test_complete_submission_passes_every_weighted_rule():
    result = check_snapshot(pr=1, names=NAMES, files=FULL_FILES)
    assert result.score == result.max_score
    assert result.gaps == []
    assert result.app_dir == APP


def test_missing_notes_are_reported_as_gaps():
    files = {k: v for k, v in FULL_FILES.items() if "BUILDING_BLOCKS" not in k and "WHAT_WE" not in k}
    result = check_snapshot(pr=2, names=list(files), files=files)
    keys = {c.key for c in result.criteria if not c.passed}
    assert {"blocks_note", "learned_note"} <= keys
    assert result.score < result.max_score


def test_unpinned_sdk_and_missing_demo_are_gaps():
    files = dict(FULL_FILES)
    files[f"{APP}/pyproject.toml"] = 'dependencies = ["openminion"]'
    files[f"{APP}/README.md"] = "# Demo\n\npip install -e .\n\nrun it\n"
    result = check_snapshot(pr=3, names=list(files), files=files)
    keys = {c.key for c in result.criteria if not c.passed}
    assert "sdk_pin" in keys
    assert "demo" in keys


def test_short_note_is_not_substantive():
    files = dict(FULL_FILES)
    files[f"{APP}/WHAT_WE_LEARNED.md"] = "It was fine."
    result = check_snapshot(pr=4, names=list(files), files=files)
    keys = {c.key for c in result.criteria if not c.passed}
    assert "learned_note" in keys


def test_demo_domain_inside_source_code_does_not_count():
    files = dict(FULL_FILES)
    files[f"{APP}/README.md"] = "# Demo\n\npip install -e .\n\nrun it\n"
    files[f"{APP}/src/demo/agent.py"] = (
        'DEMO_HINTS = ("youtube.com", "loom.com")\n'
        "from openminion.api import Agent\nagent = Agent(instructions='x')\n"
    )
    result = check_snapshot(pr=6, names=list(files), files=files)
    keys = {c.key for c in result.criteria if not c.passed}
    assert "demo" in keys


def test_agent_without_sdk_import_is_flagged():
    files = dict(FULL_FILES)
    files[f"{APP}/src/demo/agent.py"] = "print('hello')\n"
    result = check_snapshot(pr=5, names=list(files), files=files)
    keys = {c.key for c in result.criteria if not c.passed}
    assert "sdk_import" in keys
