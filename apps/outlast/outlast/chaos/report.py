"""Turns the per-run results of a benchmark into one report: a JSON file with everything,
and a page a person can read. Numbers are added up and printed; nothing is adjusted."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import UTC, datetime

from outlast.chaos.oracle import CLASSES

LABEL = "simulation, offline stub provider"
ARM_ORDER = ("baseline1", "baseline2", "outlast", "outlast_view")
ARM_NAMES = {
    "baseline1": "Stock A2A jobs, same-key retry",
    "baseline2": "Stock A2A jobs, fresh-key retry with its own duplicate guard",
    "outlast": "Outlast, live view off",
    "outlast_view": "Outlast, live view on",
}
OUTLAST_ARMS = ("outlast", "outlast_view")
NEVER = ("duplicated", "wrong", "lost")       # Outlast's guarantee, whatever happens
NOT_AFTER_SETTLING = ("stuck", "unacknowledged")

COLUMNS = {
    "completed": "one ledger row, and the sender of that input was told it is done",
    "duplicated": "more than one ledger row for one business key",
    "wrong": "a row holding input nobody sent, or a sender told \"done\" for input that is not what was recorded",
    "lost": "no ledger row, yet a sender was told it is done",
    "failed": "no ledger row, and every sender was told so (gave up, dead, or conflict)",
    "stuck": "no ledger row, and a sender was still trying when the run ended",
    "unacknowledged": "one ledger row, but the sender of that input was never told it is done",
}

NOT_IN_THIS_WORKLOAD = ("REJECTED", "CANCELLED", "MISSING")  # sender states nothing here should produce

ASSUMPTIONS = (
    "Everything ran on one machine against a local stand-in for the model provider. No real model and no real "
    "network were involved, so this measures the plumbing around the model, not the model.",
    "The workload is one kind of job: a fixed number of model calls, then one row written to a ledger. In the "
    "Outlast arms the ledger is a table in the same SQLite file as the job store, which is the mode Outlast "
    "promises exactly-once for. Effects on outside systems (a message, an HTTP call) are at-least-once in "
    "Outlast and are not measured here. There are no cancels, no approvals, no workflow changes and no invalid "
    "input, so the zeros below speak for this workload and these faults, not for those paths.",
    "The clock is sped up, the same for every process. Waits, backoffs, latencies and fault durations are in "
    "simulated seconds. What the machine really does is not sped up: starting a process, a request over "
    "loopback and a write to disk take the real time they take, and each real second counts as `clock_speed` "
    "simulated seconds. A process that needs one real second to start is away for minutes of simulated time, "
    "in every arm. So the times below are longer than they would be at real speed and are for comparing the "
    "arms with each other, not for predicting real durations.",
    "OpenMinion's A2A layer keeps real time and takes its stale-heartbeat limit in whole seconds, never less "
    "than one. The stock arms are given 1 real second. At the default clock speed of 300 that is 300 simulated "
    "seconds, the limit OpenMinion ships with; at another speed it is that many simulated seconds instead (see "
    "`a2a_stale_heartbeat_clock_seconds` in the settings). The limit decides two things for a stock arm: how "
    "long a job may run before a second process on the same A2A store fails it, and how long it takes to "
    "learn that a job died with its worker.",
    "In `replay` mode the stand-in provider replays, hour by hour, the failure rate and latency of Cortensor "
    "Portal's public statistics for the 7 days to 2026-12-17 (137 hours that had traffic; latency drawn from a "
    "lognormal through each hour's p50 and p95, capped at 900 s). When a run goes on past the last hour, in the "
    "settle phase, the week starts again from its first hour. The file does not say how long a failed request "
    "took, so a failure takes as long as a success. In `fixed:<rate>` mode every request fails with that "
    "probability.",
    "A model call is abandoned after the call timeout in the settings, in every arm. The stand-in's latency "
    "reaches 900 s, so with the default of 600 s the slowest requests count as failures for everyone. An A2A "
    "request is likewise abandoned after the request timeout in the settings.",
    "Every arm of a seed meets the same schedule (same jobs, same faults, same times; see the digest). Kills and "
    "freezes land at real moments, so the stock arms' counts move a little from run to run. Outlast's zeros "
    "must not.",
    "Faults: the worker is killed, the sender is killed, the worker is frozen (a closed laptop), the link is cut "
    "(dropped, stalled, or replies lost), and OpenMinion's own read-only `a2actl agents list` is run against the "
    "worker's A2A store. After the fault phase comes a settle phase with no faults; whatever is unfinished at its "
    "end is `stuck`.",
    "A duplicate is the same sender submitting the same key and input again, one extra submission, from a "
    "second outbox that has no record of the first (it lives in the same sender process and dies with it). A "
    "conflict is another sender reusing the key with other input, also one extra submission. The same key and "
    "input from a different sender is not in the benchmark. Outlast would answer that CONFLICT, because a key "
    "belongs to its sender; this is the one case where its stricter rule costs something, since that second "
    "sender is told of a conflict although its input is what was recorded.",
    "The stock-A2A arms are our reading of how one would use A2A jobs; its docs give no retry rule. Where a choice "
    "had to be made they got the benefit of it: a crash-safe to-do list on the sender, an unreachable worker "
    "never counted as a failed try, the same poll backoff as Outlast, and model calls retried inside a job as "
    "often as OpenMinion retries them by default. One choice cuts both ways: a job still unfinished at the "
    "deadline in the settings is tried again, which rescues `baseline2` from jobs that will never finish, but "
    "in `baseline1` each such expiry uses up one of its five retries.",
)


def spread(values: Iterable[float]) -> dict | None:
    """Median, 95th percentile (nearest rank) and maximum, or None for no values."""
    ordered = sorted(values)
    if not ordered:
        return None

    def rank(share: float) -> float:
        return ordered[max(0, math.ceil(share * len(ordered)) - 1)]

    return {"n": len(ordered), "p50": rank(0.5), "p95": rank(0.95), "max": ordered[-1]}


def violations(report: dict) -> list[str]:
    out = []
    for run in report["runs"]:
        if run["arm"] not in OUTLAST_ARMS:
            continue
        settled = run["phases"]["settled"]
        for name in CLASSES:
            count = run["counts"][name]
            if count and (name in NEVER or name in NOT_AFTER_SETTLING):
                suffix = "" if settled or name in NEVER else " (did not settle)"
                out.append(f"{run['arm']}, seed {run['seed']}: {count} {name}{suffix}")
        for state in NOT_IN_THIS_WORKLOAD:
            count = (run.get("sender_states") or {}).get(state, 0)
            if count:
                out.append(f"{run['arm']}, seed {run['seed']}: {count} sender row{'s' if count != 1 else ''} "
                           f"ended {state}")
    return out


def build_report(results: list[dict], *, run_id: str, options: dict, errors: list[dict] | None = None) -> dict:
    order = {arm: index for index, arm in enumerate(ARM_ORDER)}
    ordered = sorted(results, key=lambda r: (r["seed"], order.get(r["arm"], len(order))))
    runs = [{**{name: value for name, value in r.items() if name != "seconds_to_record"},
             "time_to_record": spread(r.get("seconds_to_record", ()))} for r in ordered]
    arms: dict[str, dict] = {}
    for arm in sorted({r["arm"] for r in ordered}, key=lambda a: order.get(a, len(order))):
        mine = [r for r in ordered if r["arm"] == arm]
        counts = {name: sum(r["counts"][name] for r in mine) for name in CLASSES}
        requests = sum(r["provider"]["requests"] for r in mine)
        arms[arm] = {
            "name": ARM_NAMES.get(arm, arm),
            "runs": len(mine),
            "settled_runs": sum(1 for r in mine if r["phases"]["settled"]),
            "business_keys": sum(r["business_keys"] for r in mine),
            "counts": counts,
            "model_requests": requests,
            "model_failures": sum(r["provider"]["failures"] for r in mine),
            "requests_per_completed_key": round(requests / counts["completed"], 2) if counts["completed"] else None,
            "time_to_record": spread(value for r in mine for value in r.get("seconds_to_record", ())),
        }
    report = {
        "label": LABEL,
        "run_id": run_id,
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        "options": options,
        "arms": arms,
        "runs": runs,
        "errors": errors or [],
        "assumptions": list(ASSUMPTIONS),
    }
    report["violations"] = violations(report)
    return report


def _command(options: dict) -> str:
    parts = [
        "python -m outlast.chaos", f"--jobs {options['jobs']}", f"--seeds {','.join(str(s) for s in options['seeds'])}",
        f"--steps {options['steps']}", f"--provider {options['provider']}", f"--clock-speed {options['clock_speed']:g}",
        f"--hours {options['hours']:g}", f"--settle-hours {options['settle_hours']:g}",
    ]
    if tuple(options["arms"]) != ARM_ORDER:
        parts.append(f"--arms {','.join(options['arms'])}")
    if not options.get("faults", True):
        parts.append("--no-faults")
    return " ".join(parts)


def _cells(values) -> str:
    return " | ".join("–" if value is None else str(value) for value in values)


def _times(found: dict | None, names: tuple[str, ...]) -> list[str | None]:
    return [None if found is None else f"{found[name]:.0f}" for name in names]


def _versus(ours: float, theirs: float, less: str, more: str) -> str:
    if not theirs or ours == theirs:
        return "the same"
    share = abs(ours - theirs) / theirs * 100
    return f"{share:.0f}% {less if ours < theirs else more}"


def _reading(arms: dict[str, dict]) -> list[str]:
    """What the stock arms did, in sentences computed from the table. Nothing is said that the
    numbers do not show."""
    ours = arms.get("outlast") or arms.get("outlast_view")
    ours_clean = bool(ours) and ours["business_keys"] > 0 and ours["counts"]["completed"] == ours["business_keys"]
    lines = []
    for arm, total in arms.items():
        if arm in OUTLAST_ARMS:
            continue
        keys, counts = total["business_keys"], total["counts"]
        if not keys:
            continue
        if counts["completed"] < keys:
            rest = ", ".join(f"{counts[name]} {name}" for name in CLASSES if name != "completed" and counts[name])
            lines.append(f"- `{arm}` completed {counts['completed']} of {keys} business keys "
                         f"({counts['completed'] / keys * 100:.1f}%). The rest: {rest}.")
            continue
        line = f"- `{arm}` recorded every one of its {keys} business keys exactly once"
        line += ", as Outlast did." if ours_clean else "."
        if arm == "baseline2":
            line += (" It gets there by hand: a crash-safe to-do list on the sender, a new sender-scoped key for "
                     "every try, a deadline, and a duplicate check inside its ledger transaction.")
            if ours_clean:
                requests = _versus(ours["model_requests"], total["model_requests"], "fewer", "more")
                line += (f" Against it, Outlast made {requests} model requests ({ours['model_requests']} against "
                         f"{total['model_requests']})")
                mine, theirs = ours["time_to_record"], total["time_to_record"]
                if mine and theirs:
                    waited = _versus(mine["p95"], theirs["p95"], "shorter", "longer")
                    line += (f" and its 95th-percentile time to record was {waited} ({mine['p95']:.0f} s against "
                             f"{theirs['p95']:.0f} s)")
                line += "."
        lines.append(line)
    return lines


def render_markdown(report: dict) -> str:
    options, arms, runs = report["options"], report["arms"], report["runs"]
    lines = [
        f"# Outlast chaos benchmark: {report['label']}",
        "",
        f"Run `{report['run_id']}`, {report['created_utc']} UTC. {options['jobs']} jobs per seed, seeds "
        f"{', '.join(str(s) for s in options['seeds'])}, {options['steps']} model calls per job, provider "
        f"`{options['provider']}`, clock ×{options['clock_speed']:g}, {options['hours']:g} simulated hours of "
        f"{'jobs and faults' if options.get('faults', True) else 'jobs'} then up to {options['settle_hours']:g} to "
        "settle.",
        "",
        "**This is a simulation.** It ran on one machine with no real model and no real network. It shows what "
        "happens to work when processes die, laptops close and links drop. It says nothing about answer quality.",
        "",
    ]
    if not options.get("faults", True):
        lines += ["**Control run: no faults.** Nothing was killed, frozen or cut; only the provider failed. It shows "
                  "how much of the damage needs no crash at all.", ""]
    if report["violations"]:
        lines += ["**Outlast broke its guarantee in this run:** " + "; ".join(report["violations"]), ""]
    else:
        ours = [arms[a] for a in OUTLAST_ARMS if a in arms]
        runs_of_ours = sum(a["runs"] for a in ours)
        if len(ours) == 2:
            lines += [
                f"Outlast: 0 lost, 0 duplicated, 0 wrong. The same {max(a['business_keys'] for a in ours)} business "
                f"keys were run with the live view off and with it on ({runs_of_ours} runs).",
                "",
            ]
        elif ours:
            lines += [
                f"Outlast: 0 lost, 0 duplicated, 0 wrong in {ours[0]['business_keys']} business keys "
                f"({runs_of_ours} runs).",
                "",
            ]
    if report["errors"]:
        lines += ["**Runs that crashed and are missing below:** "
                  + "; ".join(f"{e['arm']}, seed {e['seed']}: {e['error']}" for e in report["errors"]), ""]

    lines += [
        "## Result, all seeds together",
        "",
        "| Arm | Business keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged "
        "| Model requests | Requests per completed key | Median s to record | 95th percentile | Longest |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, total in arms.items():
        lines.append(f"| {total['name']} (`{arm}`) | " + _cells(
            [total["business_keys"], *(total["counts"][name] for name in CLASSES), total["model_requests"],
             total["requests_per_completed_key"], *_times(total["time_to_record"], ("p50", "p95", "max"))]) + " |")
    lines += ["", "One business key is one piece of work that should be recorded once. Each ends in exactly one column:", ""]
    lines += [f"- **{name}**: {meaning}" for name, meaning in COLUMNS.items()]
    lines += ["", "Time to record is simulated seconds from the moment a job was due to be submitted to the moment its "
              "ledger row was written, over completed keys only. Model requests count every request the stand-in "
              "provider received, failed ones included."]

    reading = _reading(arms)
    if reading:
        lines += ["", "## Reading it", "", *reading]

    lines += [
        "",
        "## Per seed",
        "",
        "| Seed | Arm | Keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged "
        "| Model requests | Median s to record | 95th percentile | Settled | Worker kills | Sender kills | Freezes "
        "| Link cuts | Bystander runs | Wall s |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for run in runs:
        faults = run["faults_applied"]
        phases = run["phases"]
        settled = f"after {phases['settled_after_clock_seconds']:g} s" if phases["settled"] else "no"
        lines.append("| " + _cells(
            [run["seed"], f"`{run['arm']}`", run["business_keys"], *(run["counts"][name] for name in CLASSES),
             run["provider"]["requests"], *_times(run["time_to_record"], ("p50", "p95")), settled,
             faults["kill_worker"], faults["kill_sender"],
             faults["suspend_worker"], faults["partition"], faults["bystander"], run["wall_seconds"]]) + " |")

    for run in runs:
        voided = run.get("voided_attempts") or []
        if voided:
            lines += ["", f"{run['arm']}, seed {run['seed']} was run again ({len(voided)} attempt"
                          f"{'s' if len(voided) > 1 else ''} set aside: {voided[-1]})."]
    lines += ["", "Schedules (the same digest means the same jobs and faults at the same times):", ""]
    for seed in sorted({run["seed"] for run in runs}):
        digests = sorted({run["schedule_digest"] for run in runs if run["seed"] == seed})
        submissions = next(run["submissions"] for run in runs if run["seed"] == seed)
        sent = ", ".join(f"{count} {kind}" for kind, count in submissions.items())
        lines.append(f"- seed {seed}: `{'`, `'.join(digests)}` ({sent} submissions)")

    if runs:
        settings = runs[0]["settings"]
        lines += ["", "## Settings", ""]
        lines += [f"- `{name}`: {value}" for name, value in settings.items() if name != "live_view"]

    lines += ["", "## Assumptions", ""]
    lines += [f"{index}. {text}" for index, text in enumerate(report["assumptions"], 1)]
    lines += ["", "## Run it again", "", "```", "uv run " + _command(options), "```", ""]
    return "\n".join(lines)
