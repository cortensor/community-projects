from __future__ import annotations

import json
from pathlib import Path

from .schema import ListingBrief
from .tools import (
    extract_fields_from_text,
    flag_entry_blockers_from_text,
    required_sections_present,
)
from .paths import resolve_under_root


def compose_brief(path: str | Path, root: str | Path | None = None) -> ListingBrief:
    """Build a ListingBrief from one markdown note. No model is required."""
    source = Path(path)
    if root is None:
        base = source.resolve().parent
        target = source.resolve()
    else:
        base = Path(root).resolve()
        target = resolve_under_root(base, path)
    text = target.read_text(encoding="utf-8")
    fields = extract_fields_from_text(text)
    flags = flag_entry_blockers_from_text(text)
    missing = required_sections_present(text, fields)
    title = str(fields.get("title") or target.stem)
    ready = not flags and not missing
    summary_parts = [title]
    if fields.get("deadline_note"):
        summary_parts.append(f"Deadline: {fields['deadline_note']}")
    if fields.get("prize_note"):
        summary_parts.append(f"Prize: {fields['prize_note']}")
    if flags:
        summary_parts.append("Blockers: " + ", ".join(flags))
    elif missing:
        summary_parts.append("Missing: " + ", ".join(missing))
    else:
        summary_parts.append("No intake blockers flagged.")
    return ListingBrief(
        title=title,
        source_path=str(target),
        official_link=fields.get("official_link") if isinstance(fields.get("official_link"), str) else None,
        prize_note=fields.get("prize_note") if isinstance(fields.get("prize_note"), str) else None,
        deadline_note=fields.get("deadline_note") if isinstance(fields.get("deadline_note"), str) else None,
        deliverables=list(fields.get("deliverables") or []),
        blocker_flags=flags,
        missing_sections=missing,
        no_intake_blockers=ready,
        summary=" ".join(summary_parts),
    )


def brief_to_json(brief: ListingBrief) -> str:
    return json.dumps(brief.model_dump(), indent=2, ensure_ascii=False) + "\n"


_COMPARED_FIELDS = (
    "title",
    "official_link",
    "prize_note",
    "deadline_note",
    "deliverables",
    "blocker_flags",
    "missing_sections",
    "no_intake_blockers",
)


def compare_with_reference(candidate: ListingBrief, reference: ListingBrief) -> dict:
    """Compare a model-written brief with the deterministic one, field by field.

    The deterministic composer is the reference. A field matches when the values are equal
    after trimming whitespace (list fields are compared as sets). `summary` and
    `source_path` are free text and are not compared.
    """

    def norm(value):
        if isinstance(value, list):
            return sorted(str(v).strip() for v in value)
        if isinstance(value, str):
            return value.strip()
        return value

    mismatches = {}
    for field in _COMPARED_FIELDS:
        got, want = getattr(candidate, field), getattr(reference, field)
        if norm(got) != norm(want):
            mismatches[field] = {"model": got, "reference": want}
    return {
        "fields_compared": len(_COMPARED_FIELDS),
        "fields_matching": len(_COMPARED_FIELDS) - len(mismatches),
        "all_match": not mismatches,
        "mismatches": mismatches,
    }
