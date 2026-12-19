"""Pull requests linked to an issue, and who acted last across the issue and its open pull requests (ADR 0026).

The rules first decide a thread from its own posts. Only threads whose action is in `[pr_activity] actions`
are then looked at again with their pull requests, because a contributor who answers with a pull request,
a commit or a review reply has answered, even when the issue itself stays quiet.

Finding the pull requests costs nothing for open ones already in the snapshot ("#n" or ".../issues/n" in
their title, body or comments); the issue timeline adds the cross-referenced ones, merged or closed too.
Each pull request becomes events `{pr, at, maintainer, kind}`: no text and no login is kept. Bot logins
(`bot_suffix`) are ignored. Events after the sweep's clock are dropped, so an old snapshot is judged with
what was known then. Windows come from `[windows]`; nothing here hard-codes a day count or a kind.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

from followthrough import rules
from followthrough.github import is_maintainer
from followthrough.state import parse_ts

FIELD = "pr_activity"  # thread key holding {"prs": [...], "events": [...]} once collected
KINDS = ("opened", "comment", "review", "inline", "commit", "force-push")
# timeline event name -> our kind (the timeline's "reviewed" covers approvals and change requests)
_TIMELINE = {"commented": "comment", "reviewed": "review", "line-commented": "inline",
             "committed": "commit", "head_ref_force_pushed": "force-push"}


def settings(policy: Mapping[str, Any]) -> Mapping[str, Any]:
    cfg = policy["pr_activity"]
    unknown = [k for k in cfg["kinds"] if k not in KINDS]
    if unknown:
        raise ValueError(f"[pr_activity] kinds: unknown {unknown}; known {list(KINDS)}")
    if not set(cfg["actions"]) <= set(rules.ACTIONS):
        raise ValueError(f"[pr_activity] actions: unknown action in {cfg['actions']}; known {list(rules.ACTIONS)}")
    return cfg


def mentions(text: str, number: int) -> bool:
    """True when `text` points at issue `number` as "#n" or ".../issues/n"."""
    return re.search(rf"(?:#|/issues/){number}(?!\d)", text or "") is not None


def mentioned_by(snapshot: Mapping[str, Any], number: int) -> list[int]:
    """Open pull requests in the snapshot whose title, body or comments name issue `number` (0 requests)."""
    found = []
    for thread in snapshot["threads"]:
        if not thread.get("is_pr") or thread["number"] == number:
            continue
        texts = [thread.get("title", ""), thread.get("body", ""), *(c.get("body", "") for c in thread.get("comments", []))]
        if any(mentions(text, number) for text in texts):
            found.append(thread["number"])
    return found


@dataclass(frozen=True)
class _Raw:
    """One timeline act before roles are settled; `text` is kept only for the last maintainer message."""

    kind: str
    login: str
    at: str | None
    association: str = ""
    state: str = ""
    text: str = ""


class Collector:
    """Reads pull request activity through the read-only GitHub client; each pull request is read once."""

    def __init__(self, client: Any, owner: str, repo: str, now: datetime, policy: Mapping[str, Any]) -> None:
        self.client, self.owner, self.repo, self.now, self.policy = client, owner, repo, now, policy
        self.cfg = settings(policy)
        self._prs: dict[int, dict[str, Any]] = {}
        self._messages: dict[int, tuple[dict[str, Any] | None, str | None]] = {}

    def _bot(self, login: str) -> bool:
        return login.lower().endswith(self.cfg["bot_suffix"].lower())

    def _before(self, stamp: str | None) -> bool:
        return stamp is not None and stamp != "" and parse_ts(stamp) <= self.now

    def _maintainer(self, login: str, association: str, roles: Mapping[str, bool]) -> bool:
        return roles.get(login.lower(), is_maintainer(login, association, self.policy))

    def _linked(self, number: int) -> dict[int, dict[str, Any]]:
        """Cross-referenced pull requests of this repo from the issue timeline: number -> head facts."""
        out: dict[int, dict[str, Any]] = {}
        for event in self.client.timeline(self.owner, self.repo, number):
            source = (event.get("source") or {}).get("issue") or {}
            if event.get("event") != "cross-referenced" or "pull_request" not in source:
                continue
            full = (source.get("repository") or {}).get("full_name", f"{self.owner}/{self.repo}")
            if full.lower() != f"{self.owner}/{self.repo}".lower() or not self._before(event.get("created_at")):
                continue
            out[source["number"]] = source
        return out

    def _head(self, number: int, source: Mapping[str, Any] | None, snapshot_thread: Mapping[str, Any] | None
              ) -> dict[str, Any]:
        if snapshot_thread is not None:  # open at the snapshot: author facts are already there
            author = snapshot_thread["author"]
            return {"pr": number, "created_at": snapshot_thread["created_at"], "merged_at": None, "closed_at": None,
                    "author": author.get("login", ""), "author_maintainer": bool(author["maintainer"])}
        if source is None:
            source = self.client.issue(self.owner, self.repo, number)
        user = (source.get("user") or {}).get("login", "")
        merged = (source.get("pull_request") or {}).get("merged_at")
        return {"pr": number, "created_at": source["created_at"], "merged_at": merged,
                "closed_at": source.get("closed_at"), "author": user,
                "author_maintainer": is_maintainer(user, source.get("author_association", "NONE"), self.policy)}

    def _events(self, head: Mapping[str, Any]) -> list[dict[str, Any]]:
        number, kinds = head["pr"], set(self.cfg["kinds"])
        author = head["author"].lower()
        roles: dict[str, bool] = {author: head["author_maintainer"]} if author else {}
        raw: list[_Raw] = []
        if "opened" in kinds and not self._bot(author):
            raw.append(_Raw("opened", author, head["created_at"]))
        for event in self.client.timeline(self.owner, self.repo, number):
            kind = _TIMELINE.get(event.get("event", ""))
            if kind is None or kind not in kinds:
                continue
            if kind == "inline":
                for c in event.get("comments", []):
                    raw.append(_Raw(kind, (c.get("user") or {}).get("login", ""), c.get("created_at"),
                                    c.get("author_association", "NONE"), text=c.get("body") or ""))
            elif kind == "commit":
                raw.append(_Raw(kind, author, (event.get("committer") or {}).get("date")))
            elif kind == "force-push":
                raw.append(_Raw(kind, (event.get("actor") or {}).get("login", ""), event.get("created_at")))
            else:
                who = event.get("user") or event.get("actor") or {}
                raw.append(_Raw(kind, who.get("login", ""), event.get("submitted_at") or event.get("created_at"),
                                event.get("author_association", "NONE"), str(event.get("state") or "").lower(),
                                event.get("body") or ""))
        for r in raw:  # a login seen as maintainer anywhere counts as maintainer
            if r.association and r.login and is_maintainer(r.login, r.association, self.policy):
                roles[r.login.lower()] = True
        kept = [r for r in raw if r.login and not self._bot(r.login) and self._before(r.at)]
        events = []
        for r in kept:
            event = {"pr": number, "at": r.at, "maintainer": self._maintainer(r.login, r.association, roles),
                     "kind": r.kind}
            if r.kind == "review" and r.state:
                event["state"] = r.state
            events.append(event)
        said = [(e, r.text) for e, r in zip(events, kept, strict=True) if e["maintainer"] and r.text.strip()]
        self._messages[number] = max(said, key=lambda p: p[0]["at"], default=(None, None))
        return events

    def last_message(self, number: int) -> dict[str, Any] | None:
        """The newest maintainer text in pull request `number` ({at, kind, text}), once it was read. The text
        stays in memory and in the private snapshot; it never reaches a digest, a metric or a fixture."""
        event, text = self._messages.get(number, (None, None))
        return None if event is None else {"at": event["at"], "kind": event["kind"], "text": text}

    def pull_request(self, number: int, source: Mapping[str, Any] | None,
                     snapshot_thread: Mapping[str, Any] | None) -> dict[str, Any]:
        if number not in self._prs:
            head = self._head(number, source, snapshot_thread)
            merged = head["merged_at"] if self._before(head["merged_at"]) else None
            closed = head["closed_at"] if self._before(head["closed_at"]) else None
            state = "merged" if merged else "closed" if closed else "open"
            self._prs[number] = {"pr": number, "state": state, "merged_at": merged, "events": self._events(head)}
        return self._prs[number]

    def thread(self, snapshot: Mapping[str, Any], thread: Mapping[str, Any]) -> dict[str, Any]:
        """{"prs": [{pr, state, merged_at}], "events": [{pr, at, maintainer, kind}]} for one thread."""
        open_prs = {t["number"]: t for t in snapshot["threads"] if t.get("is_pr")}
        number = thread["number"]
        linked: dict[int, Mapping[str, Any] | None] = {n: None for n in mentioned_by(snapshot, number)}
        linked.update(self._linked(number))
        if thread.get("is_pr"):
            linked[number] = None
        prs = [self.pull_request(n, src, open_prs.get(n)) for n, src in sorted(linked.items())]
        prs = [p for p in prs if parse_ts(_created(p, thread)) <= self.now]
        return {"prs": [{k: p[k] for k in ("pr", "state", "merged_at")} for p in prs],
                "events": sorted((e for p in prs for e in p["events"]), key=lambda e: (e["at"], e["pr"]))}


def _created(pr: Mapping[str, Any], thread: Mapping[str, Any]) -> str:
    opened = [e["at"] for e in pr["events"] if e["kind"] == "opened"]
    return opened[0] if opened else thread["created_at"]


def candidates(rows: Iterable[tuple[Any, rules.Decision | None]], policy: Mapping[str, Any]) -> list[int]:
    wanted = set(settings(policy)["actions"])
    return [d.number for _, d in rows if d is not None and d.action in wanted]


def collect(client: Any, snapshot: dict[str, Any], numbers: Iterable[int], now: datetime,
            policy: Mapping[str, Any], collector: Collector | None = None) -> int:
    """Attach `pr_activity` to each named thread of the snapshot; returns how many threads got it.

    Pass the `collector` of an earlier call to read each pull request only once per sweep."""
    owner, repo = snapshot["repo"].split("/", 1)
    collector = collector or Collector(client, owner, repo, now, policy)
    wanted = set(numbers)
    done = 0
    for thread in snapshot["threads"]:
        if thread["number"] in wanted:
            thread[FIELD] = collector.thread(snapshot, thread)
            done += 1
    return done


# -- the rule -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Act:
    at: datetime
    maintainer: bool
    pr: int | None  # None = on the issue itself


def issue_acts(thread: Mapping[str, Any], bot_suffix: str) -> list[Act]:
    """The opening post and every comment on the thread itself, bots left out."""
    people = [thread, *thread.get("comments", [])]
    return [Act(parse_ts(p["created_at"]), bool(p["author"]["maintainer"]), None) for p in people
            if not str(p["author"].get("login", "")).lower().endswith(bot_suffix.lower())]


def last_actor(thread: Mapping[str, Any], activity: Mapping[str, Any], bot_suffix: str) -> Act:
    """Newest act across the issue and its open pull requests (ties: the pull request event wins)."""
    open_prs = {p["pr"] for p in activity["prs"] if p["state"] == "open"}
    acts = issue_acts(thread, bot_suffix)
    acts += [Act(parse_ts(e["at"]), bool(e["maintainer"]), e["pr"]) for e in activity["events"] if e["pr"] in open_prs]
    return max(acts, key=lambda a: (a.at, a.pr is not None))


def _day(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


def revise(decision: rules.Decision, thread: Mapping[str, Any], now: datetime,
           policy: Mapping[str, Any]) -> rules.Decision:
    """The decision once the thread's pull requests are counted.

    In this order: a pull request merged after the newest issue post, with none still open -> no action;
    an issue a maintainer opened with no contributor post and no pull request -> no action (nobody was asked);
    otherwise whoever acted last across the issue and its open pull requests: less than the window ago ->
    no action; a maintainer -> follow-up candidate; a contributor -> waiting on the maintainers.
    A thread without collected activity, or with an action not in `[pr_activity] actions`, is returned as is."""
    cfg = settings(policy)
    activity = thread.get(FIELD)
    if activity is None or decision.action not in cfg["actions"]:
        return decision
    win = rules.Windows.from_policy(policy)
    acts = issue_acts(thread, cfg["bot_suffix"])
    newest_post = max(a.at for a in acts)
    open_prs = [p for p in activity["prs"] if p["state"] == "open"]
    merged = [p for p in activity["prs"] if p["state"] == "merged" and parse_ts(p["merged_at"]) > newest_post]

    def to(action: str, reason: str, dates: dict[str, date] | None = None, where: int | None = None) -> rules.Decision:
        return replace(decision, action=action, reason=reason, dates=dates or {}, where=where, release_tag=None)

    if merged and not open_prs:
        last = max(merged, key=lambda p: p["merged_at"])
        return to(rules.NO_ACTION, "pr_merged", {"merged_on": _day(parse_ts(last["merged_at"]))}, last["pr"])
    if thread["author"]["maintainer"] and not activity["prs"] and all(a.maintainer for a in acts):
        return to(rules.NO_ACTION, "nobody_asked")
    last = last_actor(thread, activity, cfg["bot_suffix"])
    acted_on = _day(last.at)
    window = win.follow_up if last.maintainer else win.maintainer_reply
    if now - last.at < window:
        return to(rules.NO_ACTION, "recent_activity", {"acted_on": acted_on}, last.pr)
    today = _day(now)
    if last.maintainer:
        if last.pr is None and decision.action in (rules.FOLLOW_UP_DUE, rules.TAKEOVER_ALLOWED):
            return decision
        return to(rules.FOLLOW_UP_DUE, "maintainer_acted_last",
                  {"acted_on": acted_on, "follow_up_on": today, "takeover_from": today + win.after_follow_up}, last.pr)
    if last.pr is None and decision.action == rules.MAINTAINER_REPLY_PENDING:
        return decision
    return to(rules.MAINTAINER_REPLY_PENDING, "contributor_acted_last",
              {"asked_on": acted_on, "reply_due": acted_on + win.maintainer_reply}, last.pr)
