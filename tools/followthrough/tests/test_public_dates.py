"""Public dates use one convention, UTC. The baseline sweep's numbers ("34 of 403" valid readings, "13 of 36" rejected
by the quote check) must carry that sweep's UTC day wherever they appear, taken from the daily sweep table in
docs/TEST-RESULTS.md and not written into this test."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SURFACES = ["README.md", "README.ms.md", "RELEASE.md", "CHANGELOG.md", "docs/BUILD-LOG.md", "docs/TEST-RESULTS.md",
            "locales/en.toml", "locales/ms.toml"]
PHRASES = re.compile(r"\b(34 (?:of|daripada) 403|13 (?:of|daripada) 36)\b")
MONTHS = {"December": 12, "Disember": 12, "November": 11}
DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})|\b(\d{1,2}) (December|Disember|November)\b")
BLOCK_END = re.compile(r"\n\s*\n|\n(?=- |\w+ = |\| )")


def baseline_day() -> tuple[int, int]:
    """(month, day) of the UTC start of the sweep whose row has 403 open threads."""
    for line in (ROOT / "docs" / "TEST-RESULTS.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) > 4 and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", cells[0]) and "403" in cells[3:5]:
            _, month, day = cells[0].split()[0].split("-")
            return int(month), int(day)
    raise AssertionError("no daily sweep row with 403 open threads in docs/TEST-RESULTS.md")


def block(text: str, at: int) -> tuple[int, int]:
    """Bounds of the paragraph, bullet, table row or TOML line that holds position `at`."""
    start = max((m.end() for m in BLOCK_END.finditer(text, 0, at)), default=0)
    end = next((m.start() for m in BLOCK_END.finditer(text, at)), len(text))
    return start, end


def nearest_date(text: str, at: int) -> tuple[int, int] | None:
    best: tuple[int, tuple[int, int]] | None = None
    for m in DATE.finditer(text, *block(text, at)):
        day = (int(m[2]), int(m[3])) if m[1] else (MONTHS[m[5]], int(m[4]))
        dist = min(abs(m.start() - at), abs(m.end() - at))
        if best is None or dist < best[0]:
            best = (dist, day)
    return best[1] if best else None


def mentions() -> list[tuple[str, str, int]]:
    found = []
    for name in SURFACES:
        text = (ROOT / name).read_text(encoding="utf-8")
        found += [(name, text, m.start()) for m in PHRASES.finditer(text)]
    return found


def test_baseline_numbers_stay_in_the_records() -> None:
    """The READMEs and the landing page open with the frozen result (tests/test_readme_result.py); the baseline numbers
    stay, dated, in the release notes and the test results."""
    names = {name for name, _, _ in mentions()}
    assert {"RELEASE.md", "docs/TEST-RESULTS.md"} <= names


@pytest.mark.parametrize("name,text,at", mentions(), ids=lambda v: v if isinstance(v, str) and len(v) < 40 else "")
def test_baseline_sweep_numbers_carry_its_utc_day(name: str, text: str, at: int) -> None:
    near = nearest_date(text, at)
    assert near is not None, f"{name}: no date near {text[at:at + 12]!r}"
    assert near == baseline_day(), f"{name}: {text[at:at + 12]!r} is dated {near}, the sweep's UTC day is {baseline_day()}"
