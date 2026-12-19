"""Decide every thread of a snapshot from its reading, its status label and its pull request activity.

Kept apart from the sweep so it imports no model SDK: the in-browser thread check (`followthrough.check`,
ADR 0034) runs this same file in Pyodide. `followthrough.sweep` re-exports both functions.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from followthrough import labels, open_prs, pr_activity
from followthrough.rules import Decision, decide, ready_to_verify

if TYPE_CHECKING:
    from followthrough.agents import ReadOutcome, ReadReport


def decide_all(snapshot: Mapping[str, Any], report: ReadReport, now: datetime, policy: Mapping[str, Any],
               verdicts: Mapping[int, open_prs.Verdict] | None = None) -> list[tuple[ReadOutcome, Decision | None]]:
    """The rules' decision for every reading; None where the thread could not be read and has no label.

    An open pull request whose activity was read is decided by who acted last in it, with the verdict on its last
    maintainer message when it needs one (ADR 0027). A thread with one mapped status label is decided from the
    label first (ADR 0019); an unread thread whose fix is in the latest release is still READY_TO_VERIFY
    (ADR 0021). An issue that carries pull request activity is then decided again with it (ADR 0026),
    and an issue and its open pull request get one decision and one line (`open_prs.join`)."""
    threads = {t["number"]: t for t in snapshot["threads"]}
    release = snapshot.get("latest_release")
    verdicts = verdicts or {}
    rows: list[tuple[ReadOutcome, Decision | None]] = []
    for outcome in report.outcomes:
        thread, checked = threads[outcome.number], outcome.checked
        if open_prs.applies(thread, policy):
            rows.append((outcome, open_prs.decide(thread, now, policy, verdicts.get(outcome.number))))
            continue
        who = labels.waiting_on(thread, policy)
        if who is not None:
            reading = checked.state if checked and not checked.rejected else None
            rows.append((outcome, labels.decide_by_label(thread, who, reading, now, policy, release)))
        else:
            rows.append((outcome, decide(checked.state, thread, now, policy, release) if checked
                         else ready_to_verify(thread, release, policy)))
        if rows[-1][1] is not None and pr_activity.FIELD in thread:
            rows[-1] = (outcome, pr_activity.revise(rows[-1][1], thread, now, policy))
    return open_prs.join(rows, threads, policy)


def with_pr_activity(client: Any, snapshot: dict[str, Any], report: ReadReport, rows: list[tuple[ReadOutcome, Decision | None]],
                     now: datetime, policy: Mapping[str, Any], collector: pr_activity.Collector | None = None,
                     verdicts: Mapping[int, open_prs.Verdict] | None = None,
                     ) -> tuple[list[tuple[ReadOutcome, Decision | None]], int]:
    """Read the pull requests of the issues whose first decision is in `[pr_activity] actions`, then decide again.

    Only a live sweep calls this (it needs the GitHub client); returns the new rows and how many threads were read."""
    threads = {t["number"]: t for t in snapshot["threads"]}
    wanted = [n for n in pr_activity.candidates(rows, policy) if not open_prs.applies(threads[n], policy)]
    read = pr_activity.collect(client, snapshot, wanted, now, policy, collector)
    return decide_all(snapshot, report, now, policy, verdicts), read
