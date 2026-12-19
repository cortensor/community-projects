"""Run the chosen goals, then let the AI do what code cannot: see what is the same."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import GOALS, PACKS, PROBE_GOALS, Goal, files_of, run_goal, unread
from .intake import fetch
from .launch import Running, crash_finding, find_pages, outside_findings, routes, wapiti
from .models import CheckResult, Finding, GoalResult, Review, ReviewedFinding
from .notebook import ORDER, join_same, pile
from .scanners import Runner, ScanError, mask, run_local, scan_secrets

MAX_JUDGED = 8
_NO_START = "We only know how to start Flask, FastAPI, Django, Next.js, Vite and simple Node servers."
Reviewer = Callable[[Finding, Path, set[str]], Review]


@dataclass
class Report:
    results: list[CheckResult]
    unread: dict[str, int] = field(default_factory=dict)
    joined: bool = True  # False when the AI did not answer and the list still has repeated lines


@dataclass
class Minds:
    """The jobs of the AI. Each one can be missing, and the report still comes out."""

    judge: Reviewer | None = None
    join: Callable[[list[ReviewedFinding]], tuple[list[ReviewedFinding], bool]] | None = None


def minds_for(config_path: str, model_name: str, *, judge: bool = False) -> Minds:
    """Only joining. Judging one by one is off: it is slow, and not proven to be right."""

    from .specialist import review

    return Minds(
        judge=(lambda finding, project, hidden: review(
            finding, project, hidden, config_path=config_path, model_name=model_name
        )) if judge else None,
        join=lambda items: join_same(items, config_path),
    )


def audit(
    source: str,
    goals: list[str],
    minds: Minds,
    *,
    run: Runner = run_local,
    token: str = "",
    progress: Callable[[str | CheckResult], None] = lambda _: None,
) -> Report:
    """``progress`` gets "where|detail" for each step, and each pack when its tools are done."""

    # A goal by its name means the whole tool. With a dot it is one blade of it.
    blades = {b for g in GOALS.values() for b in g.blade_ids() if b in goals or g.id in goals}
    wanted = [g for g in GOALS.values() if blades & set(g.blade_ids())]
    packs = [pack for pack in PACKS if any(g.pack == pack for g in wanted)]
    with tempfile.TemporaryDirectory(prefix="jungle-") as folder, ExitStack() as stack:
        progress("open|")
        project = fetch(source, Path(folder) / "project", token)
        Path(folder).chmod(0o755)
        files = files_of(project)
        # Always first: without the list of secrets nothing may reach the model.
        leaks, hidden, no_list = [], set(), ""
        try:
            leaks, hidden = scan_secrets(project, run)
        except ScanError as exc:
            no_list = str(exc)
        running: Running | None = None
        if {"runs", "outside"} & set(packs):
            running = stack.enter_context(Running(project, hidden))

        results: list[CheckResult] = []
        everything: list[Finding] = []
        for pack in packs:
            started = time.monotonic()
            result = CheckResult(check=pack, outcome="pass", summary="")
            mine = [g for g in wanted if g.pack == pack]
            if pack == "outside":
                found = _outside(result, mine, blades, running, project, hidden, progress)
            else:
                found = []
                for goal in mine:
                    progress(f"{pack}|{goal.tool}")
                    note = GoalResult(goal=goal.id, tool=goal.tool, state="ran")
                    try:
                        if goal.id == "gitleaks":
                            if no_list:
                                raise ScanError(no_list)
                            rows = leaks
                        elif goal.id == "start":
                            rows = _start(running, project)
                        else:
                            partly: list[str] = []
                            rows = run_goal(goal, project, files, run, partly)
                            note.note = " ".join(partly)
                        if rows is None:
                            note.state = "not_needed"
                            if goal.id == "start" and any(f.endswith("package.json") for f in files):
                                note.state, note.note = "failed", _NO_START
                        else:
                            rows = [_covered(r, hidden) for r in rows if goal.blade_of(r.rule) in blades]
                            note.found = len(rows)
                            found += rows
                    except ScanError as exc:
                        note.state, note.note = "failed", str(exc)
                    result.goals.append(note)
            result.total_findings = len(found)
            result.seconds = round(time.monotonic() - started, 1)
            results.append(result)
            everything += found
            progress(_settle(result.model_copy(deep=True), [_plain(i) for i in pile(found)]))

        items = pile(everything)
        use_ai, joined = not no_list, True
        if use_ai and not minds.join:
            joined = len({i.finding.tool for i in items}) < 2  # two tools may repeat each other
        elif use_ai and items:
            progress("join|")
            items, joined = minds.join(items)
        judged = 0
        doubtful = [i for i in items if not i.finding.fact]
        for item in items:
            finding = item.finding
            if finding.fact or not use_ai or minds.judge is None or judged >= MAX_JUDGED:
                _plain(item)
                continue
            judged += 1
            progress(f"judge|{judged}/{min(len(doubtful), MAX_JUDGED)} {finding.file}")
            item.review = minds.judge(finding, project, hidden)
            if item.review.reviewed_by == "nobody":
                _plain(item)
            elif finding.goal == "start" and item.review.verdict == "false_alarm":
                # It did not start. That is a fact, whatever the model thinks of it.
                item.review = item.review.model_copy(update={"verdict": "needs_human"})
        items.sort(key=lambda i: (ORDER[i.review.severity], i.number))
        for result in results:
            _settle(result, [i for i in items if GOALS[i.finding.goal].pack == result.check])
    return Report(results, unread(files) if "code" in packs else {}, joined)


def join_later(results: list[CheckResult], minds: Minds) -> tuple[list[CheckResult], bool]:
    """Let the AI work on a finished report. False means that it has to go on with it later."""

    if minds.join is None:
        return results, True
    items = [item.model_copy(deep=True) for result in results for item in result.items]
    items, joined = minds.join(items)
    items.sort(key=lambda i: (ORDER[i.review.severity], i.number))
    return [
        _settle(result.model_copy(deep=True), [_plain(i) for i in items if GOALS[i.finding.goal].pack == result.check])
        for result in results
    ], joined


def _covered(finding: Finding, hidden: set[str]) -> Finding:
    """No tool may repeat a secret that another one found."""

    texts = ("title", "fix", "evidence", "file")
    return finding.model_copy(update={name: mask(getattr(finding, name), hidden) for name in texts})


def _plain(item: ReviewedFinding) -> ReviewedFinding:
    """What the tool said, with no opinion added."""

    finding = item.finding
    item.review = Review(
        verdict="real" if finding.fact else "unreviewed", severity=finding.tool_severity,
        reason=(finding.evidence if finding.goal == "osv" else "")[:600], fix=finding.fix[:600],
        reviewed_by=finding.tool,
    )
    return item


def _settle(result: CheckResult, items: list[ReviewedFinding]) -> CheckResult:
    result.items = [ReviewedFinding.model_validate(i.model_dump()) for i in items]
    states = {g.state for g in result.goals}
    heavy = [i for i in items if i.review.severity in {"critical", "high"}]
    if any(i.review.verdict in {"real", "unreviewed"} for i in heavy):
        result.outcome = "fail"
    elif any(i.review.verdict != "false_alarm" for i in items):
        result.outcome = "review"
    elif states <= {"not_needed"}:
        result.outcome = "not_needed"
    elif "failed" in states:
        result.outcome = "not_checked"
    elif any(g.note for g in result.goals):
        result.outcome = "review"  # a tool ran, but it did not see everything: that is not "clear"
    else:
        result.outcome = "pass"
    result.summary = " ".join(dict.fromkeys(g.note for g in result.goals if g.note))
    return result


def _start(running: Running, project: Path) -> list[Finding] | None:
    launch = running.start()
    if launch.plan.kind == "none":
        return None
    if launch.started:
        return []
    return [crash_finding(launch, project).model_copy(update={"goal": "start"})]


def _outside(
    result: CheckResult, goals: list[Goal], blades: set[str], running: Running, project: Path,
    hidden: set[str], progress: Callable[[str], None],
) -> list[Finding]:
    """Three tools look at the running app. If one fails, the others still tell what they saw."""

    state, note = "ran", ""
    try:
        launch = running.start()
        if launch.plan.kind != "web":
            state, note = "not_needed", "This project has no web page to test from outside."
            if any(project.rglob("package.json")):
                state, note = "failed", _NO_START
        elif not launch.started:
            state, note = "not_needed", "The app does not start, so it cannot be tested from outside."
    except ScanError as exc:
        state, note = "failed", str(exc)
    if state != "ran":
        result.goals = [GoalResult(goal=g.id, tool=g.tool, state=state, note=note) for g in goals]
        return []

    names = {g.id for g in goals}
    try:
        known = routes(project)
    except OSError:
        known = []  # a file we could not read: the tools still find pages by themselves

    def probe() -> list[Finding]:
        report = running.probe(known)
        load = report.get("load") or {}
        result.facts = {"pages": report.get("pages")}
        if "load" in names:
            result.facts |= {k: load.get(k) for k in ("requests", "failed", "p95_ms")}
        return [
            # A page that falls may only miss the internet we took away.
            row.model_copy(update={
                "goal": PROBE_GOALS.get(row.rule, "headers"), "tool": "Jungle probe",
                "fact": row.rule not in {"crash", "no-answer"},
            })
            for row in outside_findings(report, hidden)
        ]

    def pages() -> list[Finding]:
        seen, rows = find_pages(running, hidden)
        known.extend(p for p in seen if p not in {k.partition("?")[0] for k in known})
        return rows

    work = {"Jungle probe": probe, "Feroxbuster": pages, "Wapiti": lambda: wapiti(running, known, hidden)}
    found: list[Finding] = []
    for tool, look in work.items():
        mine = [g for g in goals if g.tool == tool]
        if not mine:
            continue
        progress(f"outside|{tool}")
        rows, state, note = [], "ran", ""
        try:
            rows = [r for r in look() if GOALS[r.goal].blade_of(r.rule) in blades]
        except ScanError as exc:
            state, note = "failed", str(exc)
        except (ValueError, KeyError, TypeError, AttributeError):
            state, note = "failed", "The outside test did not finish."
        found += rows
        result.goals += [
            GoalResult(goal=g.id, tool=tool, state=state, note=note, found=sum(r.goal == g.id for r in rows)) for g in mine
        ]
    return found
