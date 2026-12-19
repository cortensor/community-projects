"""The OpenMinion findings package (H7): repro folders, BUILDING_BLOCKS.md and LEARNED.md stay consistent.

The repro scripts themselves take 1 to 3 minutes each against a real runtime, so they are run by hand
(results in docs/TEST-RESULTS.md); these checks keep the package honest without running them.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPRO = ROOT / "repro"
PIN = next(d.split("==")[1] for d in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
           if d.startswith("openminion=="))
UPSTREAM_ISSUES = "https://github.com/openminion/openminion/issues/"
UPSTREAM_PULLS = "https://github.com/openminion/openminion/pull/"
SECTIONS = ("## Steps", "## Expected", "## Actual", "## Safe evidence")
# Source files BUILDING_BLOCKS.md cites by line; the test below checks each cited line still holds OpenMinion API use.
CITED = {"src/followthrough/agents.py", "src/followthrough/drafter.py", "src/followthrough/omhome.py",
         "src/followthrough/post.py", "src/followthrough/schedule.py"}
# OpenMinion API use that a BUILDING_BLOCKS "Where" reference must point at.
API_TOKENS = ("@tool", "subagent(", "output_type", "home.call(", "approval_callback", "ipc_port")


def repro_folders() -> list[Path]:
    return sorted(p for p in REPRO.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))


def test_at_least_three_repros_each_with_script_and_required_sections():
    folders = repro_folders()
    assert len(folders) >= 3
    index = (REPRO / "README.md").read_text(encoding="utf-8")
    for folder in folders:
        text = (folder / "README.md").read_text(encoding="utf-8")
        assert all(s in text for s in SECTIONS), folder.name
        assert f"openminion {PIN}" in text, folder.name
        assert (folder / "repro.py").is_file(), folder.name
        assert f"]({folder.name}/README.md)" in index, folder.name


def test_repro_scripts_reach_only_localhost_and_hold_no_tokens():
    for script in REPRO.rglob("*.py"):
        text = script.read_text(encoding="utf-8")
        hosts = set(re.findall(r"https?://([^/:\"'\s]+)", text))
        assert hosts <= {"127.0.0.1"}, (script.name, hosts)
        assert "api.github.com" not in text and "gh auth" not in text, script.name


def test_links_in_findings_documents_resolve():
    for name in ("BUILDING_BLOCKS.md", "LEARNED.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+)\)", text):
            if target.startswith((UPSTREAM_ISSUES, UPSTREAM_PULLS)):  # filed findings and fix proposals link upstream
                continue
            assert (ROOT / target).exists(), (name, target)
        for folder in re.findall(r"`repro/([a-z0-9-]+)`", text):
            assert (REPRO / folder / "README.md").is_file(), (name, folder)


def test_building_blocks_has_eight_blocks_and_line_references_point_at_openminion_use():
    rows = [line for line in (ROOT / "BUILDING_BLOCKS.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and not line.startswith(("| Block", "|---"))]
    assert len(rows) >= 8
    checked, cited = 0, set()
    for row in rows:
        where = row.split("|")[2]
        for path, lines in re.findall(r"`(src/followthrough/[a-z_]+\.py)((?::\d+`?(?:, `(?=:))?)+)", where):
            source = (ROOT / path).read_text(encoding="utf-8").splitlines()
            for number in map(int, re.findall(r"\d+", lines)):
                assert any(t in source[number - 1] for t in API_TOKENS), (path, number, source[number - 1])
                checked += 1
            cited.add(path)
    assert checked >= 10
    assert cited == CITED


def test_documents_name_the_pinned_openminion_version():
    for name, text in (("README.md", f"openminion {PIN} (pinned)"), ("README.md", f"OpenMinion%20SDK-{PIN}-"),
                       ("README.md", f"pinned to {PIN}."), ("README.ms.md", f"OpenMinion%20SDK-{PIN}-"),
                       ("README.ms.md", f"dipin pada {PIN}."), ("STATUS.md", f"**OpenMinion:** {PIN} (pinned)"),
                       ("BUILDING_BLOCKS.md", f"(openminion {PIN})"), ("repro/README.md", f"`openminion=={PIN}`")):
        assert text in (ROOT / name).read_text(encoding="utf-8"), (name, text)


def test_repro_upstream_code_references_are_links_pinned_to_the_sdk_version():
    """A reader outside this repository can open every upstream line a repro cites, at the version it was seen on."""
    links = 0
    for folder in repro_folders():
        text = (folder / "README.md").read_text(encoding="utf-8")
        assert not re.search(r"(?<![\w/.:#-])[\w./-]+\.py:\d+", text), folder.name
        for tag in re.findall(r"https://github\.com/openminion/openminion/blob/([^/]+)/", text):
            assert tag == f"v{PIN}", (folder.name, tag)
            links += 1
    assert links >= 5


UPSTREAM_LINE = re.compile(r"^\*\*Upstream:\*\* \[#(\d+)\]\(https://github\.com/openminion/openminion/issues/(\d+)\)", re.M)
# Documents that state where the findings stand today (release notes are dated history and are left out).
STATE_DOCS = ("README.md", "README.ms.md", "STATUS.md", "BUILDING_BLOCKS.md", "LEARNED.md", "repro/README.md")


def test_each_finding_names_its_filed_upstream_issue_everywhere_its_status_is_given():
    """A repro README names its issue once; every status table repeats that number, and none says "not filed"."""
    for folder in repro_folders():
        match = UPSTREAM_LINE.search((folder / "README.md").read_text(encoding="utf-8"))
        assert match and match.group(1) == match.group(2), f"{folder.name}: no **Upstream:** issue link"
        issue = f"#{match.group(1)}"
        for name in ("README.md", "README.ms.md", "repro/README.md"):
            rows = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
                    if line.startswith("|") and f"{folder.name}/README.md" in line]
            assert rows and all(issue in row for row in rows), (name, folder.name, issue)
    for name in STATE_DOCS:
        text = (ROOT / name).read_text(encoding="utf-8")
        for stale in ("not filed", "drafted, not", "belum difailkan", "0 issues and 0", "0 isu dan 0", "draft report"):
            assert stale not in text, (name, stale)
