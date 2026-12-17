"""Deterministic, dependency-free tools for the release-brief workflow.

These functions are deliberately pure Python: the model decides and narrates,
but parsing/grouping/counting is exact and unit-testable without a provider.
"""
from __future__ import annotations

import json
import re
from collections import Counter, OrderedDict

# Conventional-commit prefix, optional scope, optional breaking "!", then subject.
_LINE = re.compile(
    r"^(?:(?P<hash>[0-9a-f]{7,40})\s+)?"
    r"(?P<type>feat|fix|perf|refactor|docs|test|build|ci|chore|revert)"
    r"(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?:\s*(?P<subject>.+)$",
    re.IGNORECASE,
)

MAX_INPUT_BYTES = 1_048_576  # 1 MiB
MAX_INPUT_LINES = 10_000

_MD_SPECIAL = re.compile(r"([\\`*_\[\]()<>!|])")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def escape_markdown(text: str) -> str:
    """Neutralize markdown/HTML/control chars in untrusted text.

    Commit subjects and model output are untrusted: without escaping they
    can inject links, image beacons, raw HTML, or terminal escapes into
    the rendered brief.
    """
    return _MD_SPECIAL.sub(r"\\\1", _CONTROL.sub("", text))


SECTION_ORDER = [
    ("feat", "Features"),
    ("fix", "Fixes"),
    ("perf", "Performance"),
    ("refactor", "Refactors"),
    ("docs", "Documentation"),
    ("test", "Tests"),
    ("build", "Build"),
    ("ci", "CI"),
    ("chore", "Chores"),
    ("revert", "Reverts"),
    ("other", "Other changes"),
]


def parse_commits(text: str) -> list[dict]:
    """Parse `git log --oneline`-style lines into structured records.

    Non-conventional lines are kept as type ``other`` instead of being
    dropped, so a release brief never silently loses a change.
    """
    if len(text.encode("utf-8", "ignore")) > MAX_INPUT_BYTES:
        raise ValueError(f"input exceeds {MAX_INPUT_BYTES} bytes")
    if text.count("\n") + 1 > MAX_INPUT_LINES:
        raise ValueError(f"input exceeds {MAX_INPUT_LINES} lines")
    records: list[dict] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _LINE.match(line)
        if m:
            d = m.groupdict()
            records.append(
                {
                    "hash": (d["hash"] or "")[:7],
                    "type": d["type"].lower(),
                    "scope": d["scope"] or "",
                    "breaking": bool(d["breaking"]),
                    "subject": d["subject"].strip(),
                }
            )
        else:
            records.append(
                {"hash": "", "type": "other", "scope": "",
                 "breaking": False, "subject": line}
            )
    return records


def summarize_commits(text: str) -> str:
    """Return a JSON summary (counts, breaking changes, grouped subjects)."""
    records = parse_commits(text)
    counts = Counter(r["type"] for r in records)
    grouped: "OrderedDict[str, list[str]]" = OrderedDict()
    for key, title in SECTION_ORDER:
        items = [
            (f"({r['scope']}) " if r["scope"] else "") + r["subject"]
            + (f" [{r['hash']}]" if r["hash"] else "")
            for r in records if r["type"] == key
        ]
        if items:
            grouped[title] = items
    payload = {
        "total": len(records),
        "counts_by_type": dict(counts),
        "breaking_changes": [r["subject"] for r in records if r["breaking"]],
        "sections": grouped,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def render_changelog(text: str, version: str = "Unreleased") -> str:
    """Render a deterministic Markdown changelog from commit lines."""
    data = json.loads(summarize_commits(text))
    out = [f"## {escape_markdown(version)}", ""]
    if data["breaking_changes"]:
        out += ["### ⚠️ Breaking changes", ""]
        out += [f"- {escape_markdown(s)}"
                for s in data["breaking_changes"]] + [""]
    for title, items in data["sections"].items():
        out += [f"### {title}", ""]
        out += [f"- {escape_markdown(i)}" for i in items] + [""]
    if data["total"] == 0:
        out += ["_No changes._", ""]
    return "\n".join(out).rstrip() + "\n"
