"""A summary of what a job store, and a sender's outbox, recorded.

    python -m outlast report jobs.db [--outbox outbox.db] [--json]

Everything comes from the files as they are: the `jobs`, `steps` and `events` tables of a
store, the `outbox` table of a sender. The files are opened read-only, so the command can
be run while a worker is using them. Seconds are on the clock the store was written with.

The event log holds names, counts and timings and never message text, so a summary can be
shared without showing what the jobs were about.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from outlast.outbox import ATTENTION, SETTLED


class NotAStore(Exception):
    """The file is missing or is not what the command was told it is."""


def _open(path: Path, tables: set[str], what: str) -> sqlite3.Connection:
    path = Path(path)
    if not path.is_file():
        raise NotAStore(f"{path}: no such file")
    # A store that nothing has open has no -wal file. Reading it as immutable leaves the
    # folder exactly as it was; a plain read-only connection would create side files.
    wal = path.with_name(path.name + "-wal")
    uri = path.resolve().as_uri() + ("?mode=ro" if wal.exists() else "?mode=ro&immutable=1")
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        found = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError as exc:
        raise NotAStore(f"{path}: not {what} ({exc})") from exc
    if not tables <= found:
        conn.close()
        raise NotAStore(f"{path}: not {what} (it has no {', '.join(sorted(tables - found))} table)")
    return conn


def spread(values: list[float]) -> dict[str, Any]:
    """How many values, and their p50, p95 (nearest rank) and largest."""
    values = sorted(values)
    if not values:
        return {"n": 0, "p50": None, "p95": None, "max": None}

    def rank(share: float) -> float:
        return round(values[max(1, math.ceil(share * len(values))) - 1], 3)

    return {"n": len(values), "p50": rank(0.5), "p95": rank(0.95), "max": round(values[-1], 3)}


def summarize(store_path: Path) -> dict[str, Any]:
    """Jobs by state, attempts and failures by step, agent turns, time to done.

    `turns_not_repeated` is what the checkpoints saved: for every failed attempt after
    which the job was tried again, the number of that job's turns that had already
    answered. A script that starts again from the top after a failure would have run
    each of those turns once more.
    """
    conn = _open(Path(store_path), {"jobs", "steps", "events"}, "an Outlast job store")
    try:
        jobs = {row[0]: row[1] for row in conn.execute(
            "SELECT state, COUNT(*) FROM jobs GROUP BY state ORDER BY state")}
        steps: dict[str, dict[str, Any]] = {
            row[0]: {"runs": row[1], "attempts_total": row[2], "attempts_max": row[3], "failed": {}}
            for row in conn.execute(
                "SELECT name, COUNT(*), SUM(attempts), MAX(attempts) FROM steps GROUP BY name ORDER BY MIN(seq), name")
        }
        dead = Counter(
            str((json.loads(row[0]) if row[0] else {}).get("type") or "unknown")
            for row in conn.execute("SELECT error_json FROM jobs WHERE state = 'DEAD'")
        )
        failed: dict[str, Counter] = {}
        errors: Counter = Counter()
        seconds: list[float] = []
        attempted = answered = fallback_used = not_repeated = 0
        answered_by_job: Counter = Counter()
        accepted_at: dict[str, float] = {}
        to_done: list[float] = []
        for row in conn.execute("SELECT at, kind, job_key, step, data_json FROM events ORDER BY id"):
            kind, job_key = row["kind"], row["job_key"]
            data = json.loads(row["data_json"]) if row["data_json"] else {}
            if kind == "agent_turn":
                attempted += 1
                if data.get("ok"):
                    answered += 1
                    answered_by_job[job_key] += 1
                    fallback_used += bool(data.get("used_fallback"))
                    if isinstance(data.get("seconds"), int | float):
                        seconds.append(float(data["seconds"]))
                else:
                    errors[str(data.get("error_type") or "unknown")] += 1
            elif kind == "step_failed":
                failed.setdefault(row["step"] or "?", Counter())[str(data.get("error_type") or "unknown")] += 1
                if data.get("to_state") == "RETRY_WAIT":
                    not_repeated += answered_by_job[job_key]
            elif kind == "accepted":
                accepted_at.setdefault(job_key, row["at"])
            elif kind == "done" and job_key in accepted_at:
                to_done.append(row["at"] - accepted_at[job_key])
    finally:
        conn.close()
    for name, causes in failed.items():
        steps.setdefault(name, {"runs": 0, "attempts_total": 0, "attempts_max": 0, "failed": {}})
        steps[name]["failed"] = dict(sorted(causes.items()))
    return {
        "jobs": jobs,
        "steps": steps,
        "turns": {
            "attempted": attempted,
            "ok": answered,
            "success_rate": round(answered / attempted, 4) if attempted else None,
            "fallback_used": fallback_used,
            "errors": dict(sorted(errors.items())),
            "seconds": spread(seconds),
        },
        "seconds_to_done": spread(to_done),
        "turns_not_repeated": not_repeated,
        "dead": dict(sorted(dead.items())),
    }


def summarize_outbox(outbox_path: Path) -> dict[str, Any]:
    """The sender's side: what became of the jobs it sent.

    An outbox holds each row's present state, not a history. So this says how many rows
    got an error answer to a submit at least once and how many are without an answer
    right now, and cannot say how many requests were sent in all.
    """
    conn = _open(Path(outbox_path), {"outbox", "outbox_meta"}, "an Outlast outbox")
    try:
        rows = {row[0]: row[1] for row in conn.execute(
            "SELECT state, COUNT(*) FROM outbox GROUP BY state ORDER BY state")}
        settled = [row[0] for row in conn.execute(
            f"SELECT updated_at - created_at FROM outbox WHERE state IN ({', '.join('?' * len(SETTLED))})",
            sorted(SETTLED),
        )]
        since = conn.execute("SELECT value FROM outbox_meta WHERE key = 'unreachable_since'").fetchone()
        return {
            "rows": rows,
            "error_answers_at_submit": conn.execute("SELECT COUNT(*) FROM outbox WHERE submit_n > 1").fetchone()[0],
            "without_an_answer_now": conn.execute("SELECT COUNT(*) FROM outbox WHERE failures > 0").fetchone()[0],
            "needs_attention": {state: n for state, n in rows.items() if state in ATTENTION},
            "unreachable_since": float(since[0]) if since and since[0] is not None else None,
            "seconds_to_settle": spread(settled),
        }
    finally:
        conn.close()


def _table(head: tuple[str, ...], rows: list[tuple]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines


def _causes(counts: dict[str, int]) -> str:
    return ", ".join(f"{name}: {n}" for name, n in counts.items()) or "none"


def _spread_words(values: dict[str, Any]) -> str:
    if not values["n"]:
        return "none"
    return f"p50 {values['p50']} s, p95 {values['p95']} s, longest {values['max']} s (n = {values['n']})"


def render(summary: dict[str, Any] | None, outbox: dict[str, Any] | None = None, *, seconds: bool = True) -> str:
    """The summaries as Markdown. Either may be None. `seconds=False` leaves the durations
    out: on a store that was written with a sped-up clock they say nothing."""
    out: list[str] = []
    if summary is not None:
        turns = summary["turns"]
        out += ["## Jobs", ""]
        out += _table(("state", "jobs"), list(summary["jobs"].items())) + [""]
        out += ["## Steps", ""]
        out += _table(
            ("step", "jobs", "attempts", "most for one job", "failed attempts by cause"),
            [(name, s["runs"], s["attempts_total"], s["attempts_max"], _causes(s["failed"]))
             for name, s in summary["steps"].items()],
        ) + [""]
        out += ["## Agent turns", ""]
        if turns["attempted"]:
            share = f"{turns['ok']} of {turns['attempted']} ({100 * turns['success_rate']:.1f} %)"
            out += [
                f"- Turns that answered: {share}",
                f"- Turns that failed, by cause: {_causes(turns['errors'])}",
                f"- Answers read by the fallback: {turns['fallback_used']}",
                f"- Turns a restart from the top would have run again: {summary['turns_not_repeated']}",
            ]
            if seconds:
                out += [f"- Seconds per turn that answered: {_spread_words(turns['seconds'])}"]
        else:
            out += ["- No agent turn was recorded."]
        out += ["", "## Outcomes", ""]
        if seconds:
            out += [f"- Seconds from accepted to done, on the store's clock: {_spread_words(summary['seconds_to_done'])}"]
        out += [f"- Jobs resting as dead, by cause: {_causes(summary['dead'])}", ""]
    if outbox is not None:
        out += ["## Sender's outbox", ""]
        out += _table(("state", "rows"), list(outbox["rows"].items())) + [""]
        since = outbox["unreachable_since"]
        out += [
            f"- Rows whose submit got an error answer at least once: {outbox['error_answers_at_submit']}",
            f"- Rows without an answer right now: {outbox['without_an_answer_now']}",
            f"- Rows that need a person, by state: {_causes(outbox['needs_attention'])}",
            (f"- No answer from the worker since {since:.0f} on the outbox's clock."
             if since is not None else "- The worker answered the last request."),
        ]
        if seconds:
            out += [f"- Seconds from submit to a settled outcome: {_spread_words(outbox['seconds_to_settle'])}"]
        out += [""]
    return "\n".join(out)
