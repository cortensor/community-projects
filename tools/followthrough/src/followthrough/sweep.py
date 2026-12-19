"""One sweep: snapshot -> readings -> guard -> rules -> digest.

Two readers produce the same `ReadOutcome`s:
- "model": one OpenMinion subagent per thread (`agents.read_threads`), spend booked in the ledger;
- "states": hand-written readings from a file (the synthetic fixture's expected answers), so the whole
  pipeline runs offline, without a key, in tests and public CI.
Either way every reading passes the quote guard (`state.verify`) before the rules see it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from followthrough import agents, config, coverage, open_prs, pr_activity, pr_reading
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.decide import (  # noqa: F401  (re-exported: sweep.decide_all)
    decide_all,
    with_pr_activity,
)
from followthrough.digest import LABELS_READER
from followthrough.ledger import ALLOW, Ledger, state_hash
from followthrough.progress import Progress
from followthrough.readings import ReadingCache
from followthrough.rules import Decision
from followthrough.spend import Spend
from followthrough.state import ThreadState, verify


def read_with_states(snapshot: Mapping[str, Any], states_doc: Mapping[str, Any]) -> ReadReport:
    """Readings from a states file, guarded exactly like model readings. Missing thread = read failure."""
    states = {s["number"]: s for s in states_doc["states"]}
    outcomes = []
    for thread in snapshot["threads"]:
        raw = states.get(thread["number"])
        if raw is None:
            outcomes.append(ReadOutcome(thread["number"], error="no_reading", source="states"))
            continue
        state = ThreadState.model_validate(raw)
        outcomes.append(ReadOutcome(thread["number"], checked=verify(state, thread), source="states"))
    return ReadReport(outcomes=outcomes, session_id="states")




def read_with_labels(snapshot: Mapping[str, Any]) -> ReadReport:
    """No model and no key (ADR 0028): `decide_all` decides what a status label, the latest release or pull
    request activity can decide; every other thread stays without a decision and is counted as not read."""
    outcomes = [ReadOutcome(t["number"], error="not_read", source=LABELS_READER) for t in snapshot["threads"]]
    return ReadReport(outcomes=outcomes, session_id=LABELS_READER)


def known_labels(snapshot: Mapping[str, Any], policy: Mapping[str, Any]) -> int:
    """How many threads carry a status label mapped in `[labels.waiting_on]` (0 = the rules are for another repo)."""
    mapped = set(policy["labels"]["waiting_on"])
    return sum(1 for t in snapshot["threads"] if mapped & {str(name) for name in t.get("labels", [])})


def deadline(started: float, max_minutes: float, turn_timeout_s: float) -> agents.Deadline:
    """Last moment a reader turn may start so that it ends inside the sweep time limit."""
    start_by = max(0.0, max_minutes * 60 - turn_timeout_s)
    return agents.Deadline(at=started + start_by, message=config.t(
        "budget.time_limit", minutes=round(start_by / 60, 1), limit=max_minutes, turn_s=turn_timeout_s))


def read_with_model(snapshot: Mapping[str, Any], now: datetime, root: Path,
                    cache_cfg: Mapping[str, Any] | None = None, until: agents.Deadline | None = None,
                    policy: Mapping[str, Any] | None = None, progress: Progress | None = None) -> ReadReport:
    """One subagent per changed thread with the configured reader model; stops at the budget limits.

    Threads unchanged since their last good reading reuse it from the reading cache (guard re-run).
    Threads the rules decide without a reading are not sent; the rest go oldest first (coverage.py, ADR 0021)."""
    models = config.load("models")
    policy = policy or config.load("policy")
    cache = ReadingCache(root, snapshot["repo"], cache_cfg or policy["readings"])
    changed, reused = cache.split(snapshot["threads"])
    to_read, skipped = coverage.split(snapshot, policy, changed, now)
    if progress is not None:
        progress.plan(to_read=len(to_read), cached=len(reused), decided=len(skipped),
                      model=models["profiles"]["reader"]["model"])
    reused = [*reused, *skipped]
    sid = agents.session_id(snapshot["repo"], now)
    report = ReadReport(outcomes=[], session_id=sid)
    if to_read:
        path = agents.write_agents_json(root, models)
        report = agents.read_threads(snapshot, to_read, config_path=path, spend=Spend(root, sid), now=now,
                                     models=models, deadline=until,
                                     on_read=progress.turn if progress else None)
        cache.update(snapshot["threads"], report.outcomes)
        cache.save()
    order = {t["number"]: i for i, t in enumerate(snapshot["threads"])}
    report.outcomes = sorted([*report.outcomes, *reused], key=lambda o: order[o.number])
    return report


def add_last_messages(report: ReadReport, last: pr_reading.LastMessageReport) -> None:
    """A limit that stopped the last-message readings stopped the sweep: say so, and count those as not reached."""
    report.stopped = report.stopped or last.stopped
    missed = set(last.not_reached)
    for outcome in report.outcomes:
        if outcome.number in missed:
            outcome.error = "budget_stopped"


def read_open_prs(client: Any, snapshot: dict[str, Any], now: datetime, root: Path, policy: Mapping[str, Any],
                  until: agents.Deadline | None = None) -> tuple[pr_activity.Collector, pr_reading.LastMessageReport]:
    """Live sweep, before the issue reader: every open pull request's activity, then one reading of the last
    maintainer message of those that need it (ADR 0027)."""
    collector = open_prs.collect(client, snapshot, now, policy)
    numbers = open_prs.needs_reading(snapshot, now, policy)
    if not numbers:
        return collector, pr_reading.LastMessageReport()
    models = config.load("models")
    sid = agents.session_id(snapshot["repo"], now)
    report = pr_reading.read_last_messages(snapshot, numbers, root=root,
                                           config_path=agents.write_agents_json(root, models),
                                           spend=Spend(root, sid), now=now, policy=policy, models=models,
                                           deadline=until)
    return collector, report


@dataclass
class DraftPlan:
    """Which draft-needing threads get a new draft this sweep, and why the others are held back."""

    todo: list[Decision] = field(default_factory=list)
    verdicts: dict[int, str] = field(default_factory=dict)  # number -> ledger verdict
    hashes: dict[int, str] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for verdict in self.verdicts.values():
            out[verdict] = out.get(verdict, 0) + 1
        return dict(sorted(out.items()))


def plan_drafts(snapshot: Mapping[str, Any], rows: Iterable[tuple[ReadOutcome, Decision | None]],
                ledger: Ledger, now: datetime, draft_actions: Iterable[str]) -> DraftPlan:
    """Ask the ledger about every decision whose action needs a draft; keep the ones it allows."""
    wanted = set(draft_actions)
    threads = {t["number"]: t for t in snapshot["threads"]}
    plan = DraftPlan()
    for _, decision in rows:
        if decision is None or decision.action not in wanted or decision.folded_into is not None:
            continue
        digest = state_hash(threads[decision.number])
        verdict = ledger.verdict(snapshot["repo"], decision.number, digest, decision.action, now)
        plan.hashes[decision.number] = digest
        plan.verdicts[decision.number] = verdict
        if verdict in ALLOW:
            plan.todo.append(decision)
    return plan


DraftFn = Callable[[list[Decision]], Iterable[Any]]  # returns outcomes with .number and .path (None = not saved)


def draft_new(snapshot: Mapping[str, Any], rows: Iterable[tuple[ReadOutcome, Decision | None]],
              ledger: Ledger, now: datetime, draft_actions: Iterable[str], draft: DraftFn) -> tuple[DraftPlan, list[Any]]:
    """Draft only what the ledger allows, then remember each draft that was actually saved.

    A draft that failed its checks is not recorded, so the next sweep tries it again."""
    plan = plan_drafts(snapshot, rows, ledger, now, draft_actions)
    if not plan.todo:
        return plan, []
    actions = {d.number: d.action for d in plan.todo}
    sid = agents.session_id(snapshot["repo"], now)
    outcomes = list(draft(plan.todo))
    for outcome in outcomes:
        if getattr(outcome, "path", None) is not None and outcome.number in actions:
            ledger.record(snapshot["repo"], outcome.number, plan.hashes[outcome.number],
                          actions[outcome.number], now, sid)
    return plan, outcomes


def run_drafts(snapshot: Mapping[str, Any], rows: list[tuple[ReadOutcome, Decision | None]], now: datetime,
               root: Path, policy: Mapping[str, Any], models: Mapping[str, Any],
               out_root: Path | None = None) -> tuple[dict[str, Any], list[Any]]:
    """The `sweep --draft` step: drafter subagents for what the ledger allows; drafts go under `out_root`.

    Returns the counts for the digest and the outcomes (for telemetry)."""
    from followthrough import drafter

    drafts = config.load("drafts")
    path = agents.write_agents_json(root, models)
    spend = Spend(root, agents.session_id(snapshot["repo"], now))

    def draft(todo: list[Decision]) -> list[Any]:
        return drafter.draft_all(snapshot["repo"], todo, config_path=path, spend=spend, now=now, root=root,
                                 models=models, drafts=drafts, policy=policy, out_root=out_root)

    with Ledger.from_policy(root, policy) as ledger:
        plan, outcomes = draft_new(snapshot, rows, ledger, now, drafts["actions"], draft)
    return ({"ledger": plan.counts(), "saved": sum(1 for o in outcomes if o.path is not None),
             "not_saved": sum(1 for o in outcomes if o.path is None)}, outcomes)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
