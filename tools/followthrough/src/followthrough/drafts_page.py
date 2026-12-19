"""Follow-up drafts next to the frozen result (ADR 0035): one draft per action row, shown folded under its row.

The drafts come from the same drafter as a sweep (drafter.py: structured facts only, never thread text), run once
by scripts/results_drafts.py over the rows of the frozen result whose action is in config/pages.toml
`results_draft_actions`. They are saved in their own file, `results_drafts_file`, so the frozen result itself is
never rewritten: `{"as_of", "snapshot", "model", "usd", "drafts": [{"number", "action", "text"}]}`. `text` is our
own model-written comment; it never carries an @mention, a user name, a title or a quote. Nothing is posted.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

from followthrough.config import t
from followthrough.drafter import MENTION
from followthrough.rules import Decision

_DRAFT_KEYS = ("number", "action", "text")


def rows(results: Mapping[str, Any], actions: Sequence[str]) -> list[Mapping[str, Any]]:
    """The rows of a results document that get a draft, in page order."""
    return [row for row in results["items"] if row["action"] in actions]


def decision(row: Mapping[str, Any]) -> Decision:
    """The rule decision a results row records, rebuilt for the drafter (dates as dates)."""
    dates = {key: date.fromisoformat(str(value)) for key, value in (row.get("dates") or {}).items()}
    return Decision(int(row["number"]), str(row["action"]), str(row["reason"]), dates, row.get("release_tag"))


def problems(results: Mapping[str, Any], drafts: Mapping[str, Any], actions: Sequence[str]) -> list[str]:
    """What keeps a drafts document from matching its result; empty list = it matches."""
    want = {int(row["number"]): row["action"] for row in rows(results, actions)}
    found: dict[int, str] = {}
    out = []
    for n, item in enumerate(drafts.get("drafts") or []):
        if set(item) != set(_DRAFT_KEYS):
            out.append(f"keys:{n}")
            continue
        number, text = int(item["number"]), str(item["text"])
        if number in found:
            out.append(f"duplicate:{number}")
        found[number] = str(item["action"])
        if want.get(number) not in (None, item["action"]):
            out.append(f"action:{number}")
        if not text.strip():
            out.append(f"empty:{number}")
        if "@" in text or MENTION.search(text):
            out.append(f"mention:{number}")
    out += [f"missing:{n}" for n in sorted(set(want) - set(found))]
    out += [f"extra:{n}" for n in sorted(set(found) - set(want))]
    if drafts.get("as_of") != results.get("as_of"):
        out.append("as_of")
    return out


def document(results: Mapping[str, Any], texts: Mapping[int, str], actions: Sequence[str], model: str,
             usd: float) -> dict[str, Any]:
    """The drafts document for `results`; raises ValueError when a row has no usable draft."""
    doc = {"as_of": results["as_of"], "snapshot": results.get("snapshot_taken_at"), "model": model,
           "usd": round(float(usd), 6),
           "drafts": [{"number": int(row["number"]), "action": row["action"], "text": texts[int(row["number"])].strip()}
                      for row in rows(results, actions) if int(row["number"]) in texts]}
    found = problems(results, doc, actions)
    if found:
        raise ValueError("drafts do not match the result: " + ", ".join(found))
    return doc


def load(path: Path) -> dict[str, Any] | None:
    """The drafts document at `path`, or None when there is none."""
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def by_number(drafts: Mapping[str, Any] | None) -> dict[int, str]:
    return {int(item["number"]): str(item["text"]) for item in (drafts or {}).get("drafts") or []}


def block(text: str, lang: str) -> str:
    """One folded draft under its row. The draft stays in English, the repository's language."""
    note = t("results.draft_note", lang)
    return (f'<details class="draft"><summary>{escape(t("results.draft_summary", lang))}</summary>'
            f'<p class="draft-note">{escape(note)}</p>'
            f'<blockquote class="draft-text" lang="en"><p>{escape(text)}</p></blockquote></details>')
