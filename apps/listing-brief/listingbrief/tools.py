from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from openminion import tool

from pydantic import ValidationError

from .paths import PathNotAllowed, resolve_under_root
from .schema import ListingBrief

_HEADING_TITLE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_LINK = re.compile(r"https?://[^\s)>\]]+")
_DEADLINE_LINE = re.compile(
    r"(?i)^(?:[-*]\s*)?(?:deadline|submission deadline|submissions close|closes)\s*[:—-]\s*(.+)$",
    re.MULTILINE,
)
_PRIZE_LINE = re.compile(
    r"(?i)^(?:[-*]\s*)?(?:prize|prize pool|rewards?)\s*[:—-]\s*(.+)$",
    re.MULTILINE,
)
_DELIVERABLE_LINE = re.compile(r"(?i)^(?:[-*]\s+).+", re.MULTILINE)

# Phrases that, in our intake notes, mark a step we cannot complete bot-only.
_BLOCKER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("discord_required", re.compile(r"(?i)\bdiscord\b.*\b(required|must|eligib)")),
    ("kyc_before_entry", re.compile(r"(?i)\b(kyc|passport|selfie|national id)\b.*\b(before|prior to)\b.*\b(entry|submit)")),
    ("fee_or_deposit", re.compile(r"(?i)\b(entry fee|submission fee|deposit required)\b")),
    ("region_lock", re.compile(r"(?i)\b(only open (?:to|for)|region(?:al)? lock|residents of)\b")),
    ("published_post_required", re.compile(r"(?i)\b(publish(?:ed)? (?:an? )?(?:x |twitter )?post|required (?:x |twitter )?thread|distribution post on x)\b")),
    ("live_face_or_call", re.compile(r"(?i)\b(live demo day|face[- ]?cam|must attend the live)\b")),
    ("phone_verification", re.compile(r"(?i)\bphone (?:verification|otp|number required)\b")),
]


# The tools take a path relative to one listing root, so a small model never has to
# copy a whole note into a tool argument. The root is set once by the caller
# (CLI, tests or library code) with set_root().
_ROOT: Path | None = None


def trace(message: str) -> None:
    """Print a timestamped line to stderr when LISTING_BRIEF_TRACE=1 (used for demo captures)."""
    if os.environ.get("LISTING_BRIEF_TRACE") == "1":
        print(f"[{time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


def set_root(root: str | Path) -> Path:
    """Set the directory all tools read from. Returns the resolved path."""
    global _ROOT
    _ROOT = Path(root).resolve()
    return _ROOT


def get_root() -> Path:
    if _ROOT is None:
        raise RuntimeError("listing root is not set; call set_root(path) first")
    return _ROOT


def _read_text(path: str) -> tuple[str | None, str | None]:
    """Return (text, error_json). Exactly one of the two is None."""
    # Small models often prefix a made-up directory. An absolute path is reduced to its
    # file name and looked up inside the root; relative paths that climb out are rejected.
    if Path(path).is_absolute():
        path = Path(path).name
    try:
        target = resolve_under_root(get_root(), path)
    except PathNotAllowed as exc:
        return None, json.dumps({"error": "path_not_allowed", "detail": str(exc)})
    if not target.is_file():
        return None, json.dumps({"error": "not_found", "path": path})
    return target.read_text(encoding="utf-8"), None


@tool(min_scope="READ_ONLY", idempotent=True, name="list_listings")
def list_listings() -> str:
    """List the markdown listing notes available to read. Returns JSON with a files list."""
    trace("tool call: list_listings()")
    base = get_root()
    if not base.is_dir():
        return json.dumps({"error": "root_not_a_directory"})
    files = sorted(str(p.relative_to(base)) for p in base.glob("*.md") if p.is_file())
    return json.dumps({"files": files})


@tool(min_scope="READ_ONLY", idempotent=True, name="read_listing")
def read_listing(path: str) -> str:
    """Read one listing note by file name (for example cortensor-hackathon-5.md). Returns JSON with its text."""
    trace(f"tool call: read_listing(path={path!r})")
    text, err = _read_text(path)
    if err:
        return err
    return json.dumps({"path": path, "text": text})


def extract_fields_from_text(text: str) -> dict[str, object]:
    title = None
    match = _HEADING_TITLE.search(text)
    if match:
        title = match.group(1).strip()
    links = _LINK.findall(text)
    official = links[0] if links else None
    deadline = None
    dmatch = _DEADLINE_LINE.search(text)
    if dmatch:
        deadline = dmatch.group(1).strip()
    prize = None
    pmatch = _PRIZE_LINE.search(text)
    if pmatch:
        prize = pmatch.group(1).strip()
    deliverables: list[str] = []
    in_deliverables = False
    for line in text.splitlines():
        lowered = line.strip().lower()
        if lowered.startswith("## ") and "deliverable" in lowered:
            in_deliverables = True
            continue
        if line.startswith("## ") and in_deliverables:
            break
        if in_deliverables and line.strip().startswith(("-", "*")):
            deliverables.append(line.strip().lstrip("-* ").strip())
    return {
        "title": title,
        "official_link": official,
        "deadline_note": deadline,
        "prize_note": prize,
        "deliverables": deliverables,
    }


@tool(min_scope="READ_ONLY", idempotent=True, name="extract_fields")
def extract_fields(path: str) -> str:
    """Extract title, first URL, deadline line, prize line and deliverable bullets from a listing note by file name. Returns JSON."""
    trace(f"tool call: extract_fields(path={path!r})")
    text, err = _read_text(path)
    if err:
        return err
    return json.dumps(extract_fields_from_text(text or ""))


def _line_is_negated(line: str) -> bool:
    """Skip notes that say a step is absent or optional."""
    return bool(re.search(r"(?i)\b(no|not|optional)\b", line))


def flag_entry_blockers_from_text(text: str) -> list[str]:
    flags: list[str] = []
    for name, pattern in _BLOCKER_PATTERNS:
        for line in text.splitlines():
            if not pattern.search(line):
                continue
            lowered = line.lower()
            if "only open" in lowered:
                flags.append(name)
                break
            if _line_is_negated(line):
                continue
            flags.append(name)
            break
    return flags


@tool(min_scope="READ_ONLY", idempotent=True, name="flag_entry_blockers")
def flag_entry_blockers(path: str) -> str:
    """Return JSON blocker_flags for steps this team cannot complete under current rules, for a listing note by file name."""
    trace(f"tool call: flag_entry_blockers(path={path!r})")
    text, err = _read_text(path)
    if err:
        return err
    return json.dumps({"blocker_flags": flag_entry_blockers_from_text(text or "")})


def required_sections_present(text: str, fields: dict[str, object]) -> list[str]:
    missing: list[str] = []
    if not fields.get("title"):
        missing.append("title")
    if not fields.get("official_link"):
        missing.append("official_link")
    if not fields.get("deadline_note"):
        missing.append("deadline")
    if not fields.get("prize_note"):
        missing.append("prize")
    if not fields.get("deliverables"):
        missing.append("deliverables")
    return missing


_SUBMITTED: list[ListingBrief] = []


def reset_submissions() -> None:
    _SUBMITTED.clear()


def submitted_briefs() -> list[ListingBrief]:
    """Briefs the model has handed in through submit_brief, oldest first."""
    return list(_SUBMITTED)


@tool(min_scope="READ_ONLY", idempotent=False, name="submit_brief")
def submit_brief(
    title: str,
    official_link: str,
    deadline_note: str,
    prize_note: str,
    deliverables: list[str],
    blocker_flags: list[str],
    summary: str,
) -> str:
    """Hand in the finished brief. Copy every value exactly from extract_fields and flag_entry_blockers; use an empty string for a missing text field. Call this once, last."""
    trace("tool call: submit_brief(...)")
    if not title.strip():
        return json.dumps(
            {"status": "rejected", "detail": "title is empty; copy the values from extract_fields first"}
        )
    missing = [
        name
        for name, value in (
            ("title", title),
            ("official_link", official_link),
            ("deadline", deadline_note),
            ("prize", prize_note),
            ("deliverables", deliverables),
        )
        if not value
    ]
    try:
        brief = ListingBrief(
            title=title,
            source_path="",
            official_link=official_link or None,
            prize_note=prize_note or None,
            deadline_note=deadline_note or None,
            deliverables=deliverables,
            blocker_flags=blocker_flags,
            missing_sections=missing,
            no_intake_blockers=not blocker_flags and not missing,
            summary=summary,
        )
    except ValidationError as exc:
        return json.dumps({"status": "rejected", "detail": str(exc)[:400]})
    _SUBMITTED.append(brief)
    return json.dumps({"status": "accepted"})


LISTING_TOOLS = [list_listings, read_listing, extract_fields, flag_entry_blockers, submit_brief]
