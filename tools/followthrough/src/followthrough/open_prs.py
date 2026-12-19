"""Open pull requests decided from their own activity, not from the issue reader (ADR 0027).

A live sweep reads the activity of every open pull request (`pr_activity.Collector`, ADR 0026) before any model
runs. The code then decides who acted last in that pull request; the issue reader never sees it:

- a draft -> no action (the author has not asked for a review), when `[open_prs] drafts_no_action`;
- the newest act less than the window ago -> no action;
- a contributor acted last -> waiting on the maintainers;
- a maintainer acted last and their last word is a review that requested changes -> follow-up due;
- a maintainer acted last otherwise (a later message can lift or park an earlier change request) -> one separate
  reading of that maintainer's last message only (`pr_reading.py`): a follow-up is due only when the reading says
  the message still asks the author for something AND quotes words found in that message. No quote, or no
  reading, is not a follow-up.

`join` makes an issue and its open pull request one line of the digest, with one decision. Nothing here
hard-codes a day count, a review state or a thread number.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

from followthrough import pr_activity, rules
from followthrough.state import parse_ts

SOURCE = "pr_activity"  # ReadOutcome.source and Decision.source of an open pull request decided here
MESSAGE = "last_maintainer_message"  # thread key: {at, kind, text} of the newest maintainer text (private snapshot)
NEEDS_READING = "needs_reading"
Rows = list[tuple[Any, "rules.Decision | None"]]  # (ReadOutcome, decision) for every open thread


@dataclass(frozen=True)
class Verdict:
    """The reading of a pull request's last maintainer message, after the quote check."""

    asks_author: bool
    quoted: bool  # the quote was found, word for word, in that message
    read: bool = True  # False: the labels reader read no message (UNREAD)

    @property
    def follow_up(self) -> bool:
        return self.asks_author and self.quoted


def settings(policy: Mapping[str, Any]) -> Mapping[str, Any]:
    cfg = policy["open_prs"]
    if not set(cfg["word_kinds"]) <= set(pr_activity.KINDS):
        raise ValueError(f"[open_prs] word_kinds: unknown kind in {cfg['word_kinds']}; known {list(pr_activity.KINDS)}")
    return cfg


def applies(thread: Mapping[str, Any], policy: Mapping[str, Any]) -> bool:
    """True for an open pull request whose activity was read, when `[open_prs] enabled`."""
    return bool(thread.get("is_pr")) and pr_activity.FIELD in thread and bool(settings(policy)["enabled"])


def own_acts(thread: Mapping[str, Any], bot_suffix: str) -> list[pr_activity.Act]:
    """The pull request's own posts and timeline acts (not the acts of other pull requests that name it)."""
    number = thread["number"]
    acts = pr_activity.issue_acts(thread, bot_suffix)
    acts += [pr_activity.Act(parse_ts(e["at"]), bool(e["maintainer"]), number)
             for e in thread[pr_activity.FIELD]["events"] if e["pr"] == number]
    return acts


def last_word(thread: Mapping[str, Any], kinds: list[str]) -> Mapping[str, Any] | None:
    """The newest maintainer event of this pull request whose kind is in `kinds` (a comment or a review)."""
    said = [e for e in thread[pr_activity.FIELD]["events"]
            if e["pr"] == thread["number"] and e["maintainer"] and e["kind"] in kinds]
    return max(said, key=lambda e: e["at"], default=None)


def _day(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


def first_look(thread: Mapping[str, Any], now: datetime, policy: Mapping[str, Any]) -> rules.Decision | str:
    """The decision the code can make alone, or NEEDS_READING (a maintainer acted last, not with a change request)."""
    cfg, bot = settings(policy), pr_activity.settings(policy)["bot_suffix"]
    win = rules.Windows.from_policy(policy)
    number = thread["number"]

    def to(action: str, reason: str, dates: dict[str, date] | None = None) -> rules.Decision:
        return rules.Decision(number, action, reason, dates or {}, source=SOURCE)

    if thread.get("draft") and cfg["drafts_no_action"]:
        return to(rules.NO_ACTION, "draft")
    last = max(own_acts(thread, bot), key=lambda a: (a.at, a.pr is not None))
    acted_on = _day(last.at)
    if now - last.at < (win.follow_up if last.maintainer else win.maintainer_reply):
        return to(rules.NO_ACTION, "recent_activity", {"acted_on": acted_on})
    if not last.maintainer:
        return to(rules.MAINTAINER_REPLY_PENDING, "contributor_acted_last",
                  {"asked_on": acted_on, "reply_due": acted_on + win.maintainer_reply})
    word = last_word(thread, list(cfg["word_kinds"]))
    if word is not None and word.get("state") == cfg["follow_up_state"]:
        return follow_up(thread, now, policy, "changes_requested")
    return NEEDS_READING


def follow_up(thread: Mapping[str, Any], now: datetime, policy: Mapping[str, Any], reason: str) -> rules.Decision:
    win, bot = rules.Windows.from_policy(policy), pr_activity.settings(policy)["bot_suffix"]
    last = max(a.at for a in own_acts(thread, bot) if a.maintainer)
    today = _day(now)
    return rules.Decision(thread["number"], rules.FOLLOW_UP_DUE, reason,
                          {"acted_on": _day(last), "follow_up_on": today, "takeover_from": today + win.after_follow_up},
                          source=SOURCE)


def decide(thread: Mapping[str, Any], now: datetime, policy: Mapping[str, Any],
           verdict: Verdict | None) -> rules.Decision | None:
    """The pull request's decision; None when it needed a reading and has none (counted as not read)."""
    first = first_look(thread, now, policy)
    if isinstance(first, rules.Decision):
        return first
    if verdict is None:
        return None
    if verdict.follow_up:
        return follow_up(thread, now, policy, "maintainer_asked")
    bot = pr_activity.settings(policy)["bot_suffix"]
    last = max(a.at for a in own_acts(thread, bot) if a.maintainer)
    reason = "maintainer_wrote_last" if verdict.read else "maintainer_wrote_last_unread"
    return rules.Decision(thread["number"], rules.NO_ACTION, reason, {"acted_on": _day(last)}, source=SOURCE)


UNREAD = Verdict(asks_author=False, quoted=False, read=False)  # labels reader: the message was not read (ADR 0028)


def unread_verdicts(snapshot: Mapping[str, Any], now: datetime, policy: Mapping[str, Any]) -> dict[int, Verdict]:
    """Labels reader: a maintainer writing last is no follow-up unless it was a change request (`first_look`)."""
    return dict.fromkeys(needs_reading(snapshot, now, policy), UNREAD)


def needs_reading(snapshot: Mapping[str, Any], now: datetime, policy: Mapping[str, Any]) -> list[int]:
    """Open pull requests whose decision waits on the reading of the last maintainer message."""
    return [t["number"] for t in snapshot["threads"]
            if applies(t, policy) and first_look(t, now, policy) == NEEDS_READING]


def join(rows: Rows, threads: Mapping[int, Mapping[str, Any]], policy: Mapping[str, Any]) -> Rows:
    """An issue and its open pull request become one line (`[open_prs] one_line_per_pair`).

    The links come from the issue's `pr_activity` (ADR 0026), not from a list of numbers. When the act that
    decided the issue happened in an open pull request, the issue takes that pull request's decision, because
    only that one knows what the maintainer's last message asks; if that message was not read, the issue counts
    as not read either. The deciding pull request, or the only open one, is then marked `folded_into` the issue,
    so it is not counted, listed or drafted a second time."""
    if not settings(policy)["one_line_per_pair"]:
        return rows
    own = {o.number: d for o, d in rows if applies(threads[o.number], policy)}
    folded: dict[int, int] = {}
    out: Rows = []
    for outcome, decision in rows:
        activity = threads[outcome.number].get(pr_activity.FIELD)
        if decision is None or activity is None or outcome.number in own:
            out.append((outcome, decision))
            continue
        mine = [p["pr"] for p in activity["prs"] if p["state"] == "open" and p["pr"] in own]
        where = decision.where if decision.where in mine else mine[0] if len(mine) == 1 else None
        if decision.where in mine:
            theirs = own[decision.where]
            decision = None if theirs is None else replace(theirs, number=outcome.number, where=decision.where)
        if where is not None:
            folded.setdefault(where, outcome.number)
        out.append((outcome, decision))
    return [(o, replace(d, folded_into=folded[o.number]) if d is not None and o.number in folded else d)
            for o, d in out]


def collect(client: Any, snapshot: dict[str, Any], now: datetime, policy: Mapping[str, Any]) -> pr_activity.Collector:
    """Read the activity of every open pull request in the snapshot (GET only) and keep, in the snapshot only,
    the last maintainer message of each. Returns the collector so the issue step reads no pull request twice."""
    owner, repo = snapshot["repo"].split("/", 1)
    collector = pr_activity.Collector(client, owner, repo, now, policy)
    if not settings(policy)["enabled"]:
        return collector

    def read(thread: dict[str, Any]) -> None:
        found = collector.pull_request(thread["number"], None, thread)
        thread[pr_activity.FIELD] = {"prs": [{k: found[k] for k in ("pr", "state", "merged_at")}],
                                     "events": sorted(found["events"], key=lambda e: e["at"])}
        if (message := collector.last_message(thread["number"])) is not None:
            thread[MESSAGE] = message

    client.each(read, [t for t in snapshot["threads"] if t.get("is_pr")])
    return collector
