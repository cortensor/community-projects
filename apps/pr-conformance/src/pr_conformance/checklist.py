"""Deterministic conformance check for Cortensor Hackathon #5 pull requests.

Every rule here is mechanical: it reads file names and text that the pull
request already contains. No model is involved, so the same snapshot always
produces the same verdict. The agent only ever adds judgement on top.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

DEMO_HINTS = (
    "youtu.be",
    "youtube.com",
    "loom.com",
    "vimeo.com",
    "streamable.com",
    "asciinema.org",
    "drive.google.com",
)
DEMO_URL_RE = re.compile(
    r"https?://(?:[\w.-]+\.)?(?:" + "|".join(h.replace(".", r"\.") for h in DEMO_HINTS) + r")/\S+",
    re.IGNORECASE,
)
DEMO_ARTIFACT_SUFFIXES = (".mp4", ".mov", ".cast", ".webm")
PIN_RE = re.compile(r"openminion\s*==\s*0\.1\.\d+", re.IGNORECASE)
SDK_IMPORT_RE = re.compile(r"^\s*(from\s+openminion|import\s+openminion)", re.MULTILINE)
AGENT_USE_RE = re.compile(r"\bAgent\s*\(")
NOTE_MIN_CHARS = 200


@dataclass
class Criterion:
    """One checklist rule and what the snapshot showed for it."""

    key: str
    label: str
    weight: int
    passed: bool
    detail: str = ""


@dataclass
class CheckResult:
    """Outcome of the deterministic pass over one pull request."""

    pr: int | None
    app_dir: str | None
    file_count: int
    criteria: list[Criterion] = field(default_factory=list)

    @property
    def score(self) -> int:
        return sum(c.weight for c in self.criteria if c.passed)

    @property
    def max_score(self) -> int:
        return sum(c.weight for c in self.criteria)

    @property
    def gaps(self) -> list[str]:
        return [f"{c.label}: {c.detail}" for c in self.criteria if not c.passed]

    def as_dict(self) -> dict:
        return {
            "pr": self.pr,
            "app_dir": self.app_dir,
            "file_count": self.file_count,
            "score": self.score,
            "max_score": self.max_score,
            "criteria": [
                {
                    "key": c.key,
                    "label": c.label,
                    "weight": c.weight,
                    "passed": c.passed,
                    "detail": c.detail,
                }
                for c in self.criteria
            ],
            "gaps": self.gaps,
        }


def detect_app_dir(names: list[str]) -> str | None:
    """Return the `apps/<slug>` directory that holds most of the PR's files."""
    counts: dict[str, int] = {}
    for name in names:
        parts = name.split("/")
        if len(parts) >= 3 and parts[0] == "apps":
            key = "/".join(parts[:2])
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    return max(counts, key=counts.get)


def _in_app(name: str, app_dir: str | None) -> bool:
    return app_dir is None or name.startswith(app_dir + "/")


def _find_by_name(files: dict[str, str], app_dir: str | None, needle: str) -> tuple[str, str]:
    """First file whose name contains `needle`, compared case-insensitively."""
    for name, body in files.items():
        if _in_app(name, app_dir) and needle.lower() in name.lower():
            return name, body
    return "", ""


def _find_by_suffix(files: dict[str, str], app_dir: str | None, suffix: str) -> str:
    for name, body in files.items():
        if _in_app(name, app_dir) and name.lower().endswith(suffix.lower()):
            return body
    return ""


def check_snapshot(
    *,
    pr: int | None,
    names: list[str],
    files: dict[str, str],
    app_dir: str | None = None,
    extra_text: str = "",
) -> CheckResult:
    """Check one pull request snapshot against the published checklist.

    `files` holds the text of the files that were fetched. `extra_text` is text
    that belongs to the submission but lives outside those files, usually the
    pull request description, where builders normally put the demo link.
    """
    app_dir = app_dir or detect_app_dir(names)
    body_text = "\n".join(
        [body for name, body in files.items() if _in_app(name, app_dir)] + [extra_text]
    )
    lowered = body_text.lower()
    result = CheckResult(pr=pr, app_dir=app_dir, file_count=len(names))

    def add(key: str, label: str, weight: int, passed: bool, detail: str = "") -> None:
        result.criteria.append(Criterion(key, label, weight, passed, detail))

    readme = _find_by_suffix(files, app_dir, "README.md")
    readme_lower = readme.lower()
    has_install = (
        ("pip install" in readme_lower)
        or ("uv " in readme_lower)
        or ("requirements.txt" in readme_lower)
        or ("run.sh" in readme_lower)
    )
    has_run = ("run" in readme_lower) or ("usage" in readme_lower)
    add(
        "readme_run",
        "README explains install and run",
        10,
        bool(readme) and has_install and has_run,
        "README missing" if not readme else "README lacks install or run instructions",
    )

    test_files = [
        n for n in names if _in_app(n, app_dir) and "/tests/" in n and n.endswith(".py")
    ]
    add("tests", "Tests are included", 15, bool(test_files), "no tests/*.py in the app directory")

    add(
        "sdk_import",
        "Imports the OpenMinion SDK",
        10,
        bool(SDK_IMPORT_RE.search(body_text)) and bool(AGENT_USE_RE.search(body_text)),
        "no `from openminion ...` plus `Agent(` in the fetched sources",
    )

    add(
        "sdk_pin",
        "Pins an openminion 0.1.x version",
        10,
        bool(PIN_RE.search(body_text)),
        "no openminion==0.1.x pin found",
    )

    # Only the README, the two notes and the pull request body count: a domain
    # string that appears inside source code is not a demo link.
    demo_scope = "\n".join(
        [
            readme,
            _find_by_name(files, app_dir, "BUILDING_BLOCKS")[1],
            _find_by_name(files, app_dir, "LEARNED")[1],
            extra_text,
        ]
    )
    demo_match = DEMO_URL_RE.search(demo_scope)
    demo_host = demo_match.group(0) if demo_match else None
    demo_artifact = next(
        (n for n in names if _in_app(n, app_dir) and n.lower().endswith(DEMO_ARTIFACT_SUFFIXES)),
        None,
    )
    if demo_host:
        demo_detail = ""
    elif demo_artifact:
        demo_detail = f"a demo file exists ({demo_artifact.split('/')[-1]}) but no public video link"
    else:
        demo_detail = "no demo video link (YouTube, Loom, Vimeo, asciinema) in the submission"
    add("demo", "Links a demo video", 10, bool(demo_host), demo_detail)

    blocks_name, blocks = _find_by_name(files, app_dir, "BUILDING_BLOCKS")
    add(
        "blocks_note",
        "BUILDING_BLOCKS_TESTED note is substantive",
        12,
        len(blocks.strip()) >= NOTE_MIN_CHARS,
        "file not found by that name"
        if not blocks_name
        else f"{blocks_name.split('/')[-1]} is {len(blocks.strip())} chars, needs {NOTE_MIN_CHARS}",
    )

    learned_name, learned = _find_by_name(files, app_dir, "LEARNED")
    add(
        "learned_note",
        "WHAT_WE_LEARNED note is substantive",
        13,
        len(learned.strip()) >= NOTE_MIN_CHARS,
        "file not found by that name"
        if not learned_name
        else f"{learned_name.split('/')[-1]} is {len(learned.strip())} chars, needs {NOTE_MIN_CHARS}",
    )

    relevance_terms = ("cortensor", "openminion", "minion", "sdk", "agent")
    hits = sum(1 for t in relevance_terms if t in lowered)
    add(
        "relevance",
        "Reads as a Cortensor/OpenMinion builder tool",
        10,
        hits >= 3,
        f"only {hits} of the expected terms appear",
    )

    add(
        "license",
        "Has a licence file",
        0,
        any(n.endswith("LICENSE") or n.endswith("LICENSE.md") for n in names),
        "no LICENSE file",
    )
    return result
