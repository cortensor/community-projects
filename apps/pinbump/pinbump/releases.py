"""Release facts: PyPI upload dates and the OpenMinion CHANGELOG.

The OpenMinion CHANGELOG groups entries under dated headings such as
``## Current package line - 2026-11-21`` instead of version numbers. PinBump
joins those dates to PyPI upload dates to decide which entries landed between
two versions.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

PYPI_URL = "https://pypi.org/pypi/openminion/json"
CHANGELOG_URL = "https://raw.githubusercontent.com/openminion/openminion/main/CHANGELOG.md"
_HEADING = re.compile(r"^## (.*?)(\d{4}-\d{2}-\d{2})(.*)$")
_TICKS = re.compile(r"`([^`]+)`")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]*")
_REFS = re.compile(r"#(\d+)")
RISK_WORDS = (
    "remove", "removed", "rename", "renamed", "rejects", "reject", "no longer", "deprecat",
    "breaking", "fail closed", "fails closed", "now requires", "now raises", "now returns",
    "instead of", "replaces", "unknown", "must",
)


@dataclass(frozen=True)
class Bullet:
    id: str  # "2026-12-02#3"
    date: dt.date
    text: str
    identifiers: frozenset[str] = field(default_factory=frozenset)
    refs: tuple[str, ...] = ()

    @property
    def risk_words(self) -> list[str]:
        low = self.text.lower()
        return [w for w in RISK_WORDS if w in low]


def _cached_get(url: str, cache: Path | None, name: str) -> str:
    if cache is not None:
        cached = cache / name
        if cached.exists():
            return cached.read_text()
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 - fixed https URLs
        body = resp.read().decode("utf-8")
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / name).write_text(body)
    return body


def release_dates(cache: Path | None = None) -> dict[str, dt.date]:
    """Map each published version to its first PyPI upload date (UTC)."""

    data = json.loads(_cached_get(PYPI_URL, cache, "pypi-openminion.json"))
    out: dict[str, dt.date] = {}
    for version, files in data.get("releases", {}).items():
        if files:
            stamp = min(f["upload_time_iso_8601"] for f in files)
            out[version] = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
    return out


def latest_version(dates: dict[str, dt.date]) -> str:
    return max(dates, key=_version_key)


def _version_key(version: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-+]", version))


def parse_changelog(text: str) -> list[Bullet]:
    """Split the changelog into dated bullets; undated sections are skipped."""

    bullets: list[Bullet] = []
    date: dt.date | None = None
    current: list[str] = []
    counter = 0

    def flush() -> None:
        nonlocal current, counter
        if date is not None and current:
            body = " ".join(line.strip() for line in current).strip()
            counter += 1
            ticks = _TICKS.findall(body)
            idents = set()
            for tick in ticks:
                idents.update(_IDENT.findall(tick))
                idents.add(tick.strip())
            bullets.append(Bullet(f"{date.isoformat()}#{counter}", date, body, frozenset(idents), tuple(_REFS.findall(body))))
        current = []

    for line in text.splitlines():
        heading = _HEADING.match(line)
        if heading:
            flush()
            date = dt.date.fromisoformat(heading.group(2))
            counter = 0
            continue
        if line.startswith("## "):
            flush()
            date = None
            continue
        if line.startswith("- "):
            flush()
            current = [line[2:]]
        elif current and line.strip():
            current.append(line)
        elif current and not line.strip():
            flush()
    flush()
    return bullets


def changelog(cache: Path | None = None) -> list[Bullet]:
    return parse_changelog(_cached_get(CHANGELOG_URL, cache, "CHANGELOG.md"))


def bullets_between(bullets: list[Bullet], start: dt.date, end: dt.date) -> list[Bullet]:
    """Entries published after ``start`` (exclusive) up to ``end`` (inclusive)."""

    return [b for b in bullets if start < b.date <= end]


@dataclass(frozen=True)
class Candidate:
    bullet: Bullet
    matched: tuple[str, ...]  # project symbols the entry names


# Names that are too common to match in prose. They still match when the entry
# puts the exact token in backticks (for example `tools` or `@tool`).
GENERIC = {"name", "names", "tool", "tools", "model", "config", "run", "init", "show", "status", "instructions", "runtime", "agent_id", "session_id", "time"}


def match_candidates(bullets: list[Bullet], symbols: set[str]) -> list[Candidate]:
    """Keep entries that name something the project actually uses.

    Backticked identifiers are matched exactly (case-sensitive). Longer,
    non-generic names also match as whole words in the prose, which catches
    CLI subcommands and API names written without backticks.
    """

    out: list[Candidate] = []
    for bullet in bullets:
        hits: set[str] = set()
        low_text = bullet.text.lower()
        for sym in symbols:
            if len(sym) < 3:
                continue
            if sym in bullet.identifiers:
                hits.add(sym)
            elif sym not in GENERIC and len(sym) >= 6 and re.search(rf"(?<![\w`.]){re.escape(sym.lower())}(?![\w])", low_text):
                hits.add(sym)
        if hits:
            out.append(Candidate(bullet, tuple(sorted(hits))))
    return out
