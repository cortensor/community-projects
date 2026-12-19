"""The digest: how many threads need each action, and one neutral line per listed thread.

`build` turns readings and decisions into a plain-JSON dict; `render_md` prints it in one language.
The digest holds thread numbers, action names, dates and counts only. The neutral line is our own
locale text filled with dates, never words from the thread, so a digest of a third-party repo
carries no third-party text.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from followthrough.config import load, t
from followthrough.github import iso
from followthrough.rules import ACTIONS, NO_ACTION, Decision

if TYPE_CHECKING:  # no model SDK at import: the in-browser check imports this file (ADR 0034)
    from followthrough.agents import ReadOutcome

DIGEST_SCHEMA = 1
READ_FAILED = "read_failed"
NOT_READ = "not_read"  # labels reader (ADR 0028): no message read, and nothing else decided the thread
LABELS_READER = "labels_reader"  # ReadOutcome.source set by sweep.read_with_labels
LABEL = "label"  # Decision.source when the maintainers' status label said who waits (ADR 0019)


def waiting_for(action: str, said: str | None, by_action: Mapping[str, str]) -> str | None:
    """Who has to act next: the party `[waiting_by_action]` names for `action` (ADR 0032), else what the reading or
    the status label `said` (NO_ACTION lines). The status label itself is shown on its own, never as "Waiting on"."""
    return by_action.get(action, said)


def _item(outcome: ReadOutcome, decision: Decision | None, by_action: Mapping[str, str]) -> dict[str, Any]:
    if decision is None:
        reason = NOT_READ if outcome.source == LABELS_READER else READ_FAILED
        return {"number": outcome.number, "action": NO_ACTION, "reason": reason, "dates": {},
                "release_tag": None, "guard_rejected": False, "source": None, "waiting_on": None, "pr": None}
    dates = {k: v.isoformat() if isinstance(v, date) else str(v) for k, v in decision.dates.items()}
    return {"number": decision.number, "action": decision.action, "reason": decision.reason, "dates": dates,
            "release_tag": decision.release_tag,
            "guard_rejected": bool(outcome.checked and outcome.checked.rejected),
            "source": decision.source, "waiting_on": waiting_for(decision.action, _waiting_on(outcome, decision), by_action),
            "pr": decision.where,
            **({"folded_into": decision.folded_into} if decision.folded_into is not None else {})}


def _waiting_on(outcome: ReadOutcome, decision: Decision) -> str | None:
    if decision.waiting_on is not None:
        return decision.waiting_on
    return outcome.checked.state.waiting_on if outcome.checked else None


def listed(items: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The digest's lines: every item except pull requests folded into their issue."""
    return [i for i in items if i.get("folded_into") is None]


def build(repo: str, now: datetime, mode: str, reader: str,
          rows: Iterable[tuple[ReadOutcome, Decision | None]], *, stopped: str | None = None,
          extra: Mapping[str, Any] | None = None, waiting_by_action: Mapping[str, str] | None = None) -> dict[str, Any]:
    """One digest as plain JSON. Items are ordered by action (as in `rules.ACTIONS`), then number.

    `counts` count lines: an issue and the open pull request folded into it (ADR 0027) count once.
    `waiting_by_action` defaults to config/policy.toml [waiting_by_action]."""
    by_action = load("policy")["waiting_by_action"] if waiting_by_action is None else waiting_by_action
    items = [_item(outcome, decision, by_action) for outcome, decision in rows]
    items.sort(key=lambda i: (ACTIONS.index(i["action"]), i["number"]))
    return {
        "schema": DIGEST_SCHEMA,
        "repo": repo,
        "as_of": iso(now),
        "mode": mode,
        "reader": reader,
        "threads": len(items),
        "counts": {a: sum(1 for i in listed(items) if i["action"] == a) for a in ACTIONS},
        "folded_prs": len(items) - len(listed(items)),
        "guard_rejected": sum(1 for i in items if i["guard_rejected"]),
        "read_failed": sum(1 for i in items if i["reason"] == READ_FAILED),
        "not_read": sum(1 for i in items if i["reason"] == NOT_READ),
        "stopped": stopped,
        "items": items,
        **(dict(extra) if extra else {}),
    }


def line(item: Mapping[str, Any], lang: str) -> str:
    """The neutral one-line explanation for an item, from the locale file."""
    text = t(f"reasons.{item['reason']}", lang, **item["dates"], release_tag=item["release_tag"] or "")
    if item.get("pr") is not None:
        text = f"{text} {t('digest.in_pr', lang, pr=item['pr'])}"
    return f"{text} {t('digest.from_label', lang)}" if item.get("source") == LABEL else text


def unread(digest: Mapping[str, Any]) -> int:
    """Threads without a reading and without a decision: failed reads, and threads the labels reader leaves."""
    return int(digest["read_failed"]) + int(digest.get(NOT_READ, 0))


def as_of_key(section: str, digest: Mapping[str, Any]) -> str:
    """The "as of" text: a sweep with unread threads must not say that all of them were read,
    and the labels reader, which reads no message, never says "read"."""
    if digest.get("reader") == "labels":
        return f"{section}.as_of_labels"
    return f"{section}.as_of_partial" if unread(digest) else f"{section}.as_of"


def left_numbers(digest: Mapping[str, Any]) -> str:
    """"#101, #102": the threads the labels reader left without a decision; empty when there are none."""
    return ", ".join(f"#{i['number']}" for i in digest["items"] if i["reason"] == NOT_READ)


def render_md(digest: Mapping[str, Any], lang: str, list_actions: Sequence[str]) -> str:
    """Markdown digest in `lang`: counts table, listed actions with one line per thread, footnotes."""
    out = [f"# {t('digest.title', lang, repo=digest['repo'])}", "",
           t(as_of_key("digest", digest), lang, as_of=digest["as_of"], threads=digest["threads"],
             unread=unread(digest)), ""]
    if digest.get("reader") == "labels":
        out += [f"> {t('digest.labels_note', lang, not_read=digest.get(NOT_READ, 0))}", ""]
        if left_numbers(digest):
            out += [f"> {t('digest.not_read_list', lang, numbers=left_numbers(digest))}", ""]
    if digest.get("stopped"):
        out += [f"> {t('digest.partial', lang, reason=digest['stopped'])}", ""]
    out += [f"| {t('digest.col_action', lang)} | {t('digest.col_threads', lang)} |", "|---|---:|"]
    out += [f"| {t(f'actions.{a}', lang)} | {n} |" for a, n in digest["counts"].items()]
    for action in list_actions:
        items = [i for i in listed(digest["items"]) if i["action"] == action]
        if not items:
            continue
        out += ["", f"## {t(f'actions.{action}', lang)} ({len(items)})", ""]
        out += [f"- #{i['number']}: {line(i, lang)}" for i in items]
    out += ["", t("digest.guard_note", lang, rejected=digest["guard_rejected"], failed=digest["read_failed"])]
    return "\n".join(out) + "\n"


def write(digest: Mapping[str, Any], markdown: str, out_root: Path) -> Path:
    """Write digest.json + digest.md under <out_root>/<YYYY-MM-DD of as_of>/; returns that folder."""
    folder = out_root / digest["as_of"][:10]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "digest.json").write_text(json.dumps(digest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (folder / "digest.md").write_text(markdown, encoding="utf-8")
    return folder
