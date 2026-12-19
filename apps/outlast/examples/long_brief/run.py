"""The measurement: the same briefs, run three ways against the same provider, with every
model request counted on the wire.

  one_shot  the plain script: five turns in a row; the first failure ends the brief.
  restart   the plain script in a retry loop: after a failure it waits (Outlast's backoff)
            and starts again from the top, until it has used as many turn attempts as the
            job may use at most.
  durable   the Outlast job: each turn is a checkpointed step; a failed turn is tried
            again and the finished ones are kept.

Requests pass through a counting relay on 127.0.0.1, which records what kind each was,
its status and how long it took, and stores no text and no key.

Offline (profiles "stub" and "stub-portal") the provider is a stub model that answers
every turn properly and fails requests on purpose: at a flat rate, or at the rate of one
hour of Cortensor's public Portal statistics per brief. Nothing offline is timed, so
nothing is said about durations there.

A provider with a request allowance (the Portal's free plan: 100 in any 2 hours) is given
as a `Quota`. The run then waits for room before a plain-script brief and before every
turn attempt of the job, so that no request is refused for the allowance, and its report
leaves that waiting out of the times.

A run folder holds home/ (an OpenMinion home of its own), relay.jsonl, results.jsonl,
jobs.db, run.json, report.json and report.md. Running the same command again continues
it: a brief that has its result line is not run again, and a job that was under way goes
on from its last finished turn.
"""

from __future__ import annotations

import json
import os
import random
import time
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx

from examples.long_brief.brief import (
    BRIEFS_SQL,
    METHOD,
    STEPS,
    TURN_REQUESTS,
    register,
    run_one_shot,
)
from examples.long_brief.competent import competent
from examples.long_brief.profiles import OFFLINE_KEY, Profile, build_home, check_key
from examples.long_brief.topics import TOPICS
from outlast.backoff import Backoff
from outlast.chaos.flaky_provider import load_replay
from outlast.clock import Clock
from outlast.report import render as render_store
from outlast.report import spread, summarize
from outlast.service import JobService
from outlast.store import JobStore
from outlast.testing.quota import Quota, waited_words
from outlast.testing.relay import Relay
from outlast.testing.stub_model import StubModel
from outlast.worker import Worker
from outlast.workflow import MODEL_ATTEMPTS, Registry

MODES = ("one_shot", "restart", "durable")
STATS = Path(__file__).resolve().parents[2] / "research" / "portal-stats-7d-2026-12-17.json"
OFFLINE_CLOCK = 600.0  # waits between tries are 600 times shorter offline; outcomes do not depend on it
SENDER = "long_brief.runner"
_FINAL = ("DONE", "DEAD", "REJECTED", "CANCELLED")
BRIEF_REQUESTS = TURN_REQUESTS * len(STEPS)  # the most a plain-script brief sends
PATIENCE = 3 * 3600.0  # at a brief's start, a longer wait for the allowance stops the run instead
_SET_ASIDE = ("one_shot", "restart")  # ways in which one refusal for the allowance decides the brief
_BANDS = ((0.05, "under 5 %"), (0.5, "5 to 50 %"), (0.6, "50 to 60 %"), (1.01, "60 % and more"))


class BadSettings(ValueError):
    """The options do not go together."""


class SettingsChanged(Exception):
    """The run folder was started with other settings."""


def hour_for(index: int, runs: int, hours: int) -> int:
    """Which hour of the statistics brief number `index` (from 0) meets: even steps through
    the week, and around again when there are more briefs than hours."""
    return (index * hours) // runs if runs <= hours else index % hours


def _fail_rates(fail: str, runs: int) -> list[float]:
    """The share of requests that fail, for each brief."""
    if fail == "none":
        return [0.0] * runs
    if fail == "replay":
        hours = load_replay(STATS)
        return [round(hours[hour_for(i, runs, len(hours))].fail_rate, 4) for i in range(runs)]
    try:
        kind, _, number = fail.partition(":")
        rate = float(number)
    except ValueError:
        rate, kind = -1.0, ""
    if kind != "flat" or not 0.0 <= rate <= 1.0:
        raise BadSettings(f"--fail must be none, replay or flat:<share between 0 and 1>, not {fail!r}")
    return [rate] * runs


def _settings(profile: Profile, *, runs: int, modes: tuple[str, ...] | None, upstream: str | None, lean: bool,
              fail: str, seed: int, reply: str, budget: int, clock_speed: float | None,
              allowance: str | None = None) -> dict[str, Any]:
    live = not profile.offline
    if modes is None:
        modes = ("one_shot", "durable") if live else MODES
    unknown = [mode for mode in modes if mode not in MODES]
    if unknown or not modes:
        raise BadSettings(f"--modes takes {', '.join(MODES)}; not {', '.join(unknown) or 'nothing'}")
    if runs < 1 or budget < 1:
        raise BadSettings("--runs and --budget must be 1 or more")
    if reply not in ("plain", "respond"):
        raise BadSettings(f"--reply must be plain or respond, not {reply!r}")
    built_in = profile.offline and upstream is None
    if not built_in and (fail != "none" or reply != "plain"):
        raise BadSettings("--fail and --reply shape the built-in stub model; they cannot be used with "
                          "a live provider or with --upstream")
    if clock_speed is None:
        clock_speed = 1.0 if live else OFFLINE_CLOCK
    if clock_speed <= 0 or (live and clock_speed != 1.0):
        raise BadSettings("--clock-speed must be positive, and 1 for a live provider")
    _fail_rates(fail, 1)
    return {
        "profile": profile.name, "label": profile.label, "model": profile.model, "live": live,
        "provider": "built-in stub" if built_in else ("given with --upstream" if upstream else "the profile's"),
        "runs": runs, "modes": [mode for mode in MODES if mode in modes], "lean": lean, "fail": fail,
        "seed": seed, "reply": reply, "budget": budget, "clock_speed": float(clock_speed),
        "turn_timeout": profile.turn_timeout, "openminion": version("openminion"), "allowance": allowance,
    }


def _same_run(out: Path, settings: dict[str, Any]) -> dict[str, Any]:
    """Write the settings on the first run; on a later one, insist they are the same."""
    path = out / "run.json"
    if path.exists():
        stored = json.loads(path.read_text())
        changed = sorted(name for name in settings if stored.get(name) != settings[name])
        if changed:
            raise SettingsChanged(
                f"{out} was started with other settings ({', '.join(changed)}). "
                "Use the settings in its run.json, or another --out folder.")
        return stored
    stored = {**settings, "started": datetime.now(UTC).strftime("%Y-%m-%d")}
    path.write_text(json.dumps(stored, indent=2) + "\n")
    return stored


def _mend(path: Path) -> None:
    """Cut off a last line that a killed process left half written, so that the next
    line appended does not run into it."""
    if not path.exists():
        return
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        path.write_bytes(data[: data.rfind(b"\n") + 1])


def _records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _results(out: Path) -> list[dict[str, Any]]:
    return _records(out / "results.jsonl")


# ---- the three ways ----------------------------------------------------------------------


def _one_shot(topic: str, key: str, timeout: float) -> dict[str, Any]:
    got = run_one_shot(topic, key=key, timeout=timeout)
    return {
        "ok": got["ok"], "turns_ok": got["turns_done"], "turn_attempts": got["turns_done"] + (not got["ok"]),
        "error_type": got["error_type"], "seconds": got["seconds"],
    }


def _restart(topic: str, key: str, timeout: float, *, turn_budget: int, clock: Clock, rng: random.Random,
             room: Any = None) -> dict[str, Any]:
    began = time.monotonic()
    backoff = Backoff()
    tries = turns_ok = turn_attempts = 0
    while True:
        tries += 1
        if room is not None:
            room(BRIEF_REQUESTS)
        got = run_one_shot(topic, key=f"{key}-try{tries}", timeout=timeout)
        turns_ok += got["turns_done"]
        turn_attempts += got["turns_done"] + (not got["ok"])
        if got["ok"] or turn_attempts >= turn_budget:
            break
        clock.sleep(backoff.delay(tries, rng))
    return {
        "ok": got["ok"], "turns_ok": turns_ok, "turn_attempts": turn_attempts, "tries": tries,
        "error_type": got["error_type"], "seconds": round(time.monotonic() - began, 3),
    }


def _durable(topic: str, key: str, *, service: JobService, store: JobStore) -> dict[str, Any]:
    reply = service.submit({"job_key": key, "method": METHOD, "input": {"topic": topic}}, SENDER)
    if reply.get("state") in ("ERROR", "CONFLICT"):
        raise RuntimeError(f"{key} could not be submitted: {reply}")
    while (job := store.get(key)) is None or job.state not in _FINAL:
        time.sleep(0.02)
    turns = [row for row in store.steps(key) if row.name in STEPS]
    return {
        "ok": job.state == "DONE", "state": job.state,
        "turns_ok": sum(row.state == "DONE" for row in turns),
        "turn_attempts": sum(row.attempts for row in turns),
        "error_type": (job.error or {}).get("type"),
        "seconds": round(job.updated_at - job.created_at, 3),  # on the store's clock, stops included
    }


# ---- a run -------------------------------------------------------------------------------


def run(profile: Profile, *, runs: int, out: Path, modes: tuple[str, ...] | None = None, upstream: str | None = None,
        lean: bool = True, fail: str = "none", seed: int = 1, reply: str = "plain", budget: int = MODEL_ATTEMPTS,
        clock_speed: float | None = None, quota: Quota | None = None) -> dict[str, Any]:
    """Run, or continue, the measurement in `out` and return its report.

    `upstream` sends the requests to that base URL in place of the profile's provider (or
    of the built-in stub). `fail` is "none", "replay" or "flat:<share>" and `reply` is
    "plain" or "respond": both shape the built-in stub only. `budget` is the attempts one
    turn of the job may use; the retry loop may use budget x 5 turn attempts in all.

    `quota` is the provider's request allowance. The run waits for room in it; when at a
    brief's start there is none for longer than PATIENCE, it raises QuotaSpent, and the
    same call made later goes on from there.
    """
    settings = _settings(profile, runs=runs, modes=modes, upstream=upstream, lean=lean, fail=fail, seed=seed,
                         reply=reply, budget=budget, clock_speed=clock_speed,
                         allowance=quota.words() if quota is not None else None)
    check_key(profile)  # before a folder is made or a request sent
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    settings = _same_run(out, settings)
    _mend(out / "results.jsonl")
    _mend(out / "relay.jsonl")
    rates = _fail_rates(fail, runs)
    finished = {(line["key"], line["mode"]) for line in _results(out)}
    clock = Clock(settings["clock_speed"])
    rng = random.Random(f"{seed}:waits")

    with ExitStack() as stack:
        stub = stack.enter_context(StubModel()) if settings["provider"] == "built-in stub" else None
        target = stub.url if stub is not None else (upstream or profile.upstream)
        relay = stack.enter_context(Relay(target, log_path=out / "relay.jsonl", quota=quota))
        env = build_home(profile, out / "home", base_url=relay.url, lean=lean)
        before = {name: os.environ.get(name) for name in env}
        stack.callback(lambda: [os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
                                for name, value in before.items()])
        os.environ.update(env)

        store = JobStore(out / "jobs.db", clock=clock)
        stack.callback(store.close)
        store.connection().execute(BRIEFS_SQL)
        registry = Registry()

        def room(need: int) -> None:  # at a brief's start: stop the run sooner than sleep for days
            if quota is not None:
                quota.wait(need, patience=PATIENCE)

        register(registry, timeout=profile.turn_timeout, clock=clock, budget=budget,
                 before_turn=(lambda: quota.wait(TURN_REQUESTS)) if quota is not None else None)
        worker = Worker(store, registry, pool_size=1, poll_interval=0.02, seed=seed)
        worker.start()
        stack.callback(worker.stop, 5.0)
        service = JobService(store, worker)

        for index in range(runs):
            key, topic = f"brief-{index + 1:03d}", TOPICS[index % len(TOPICS)]
            for mode in settings["modes"]:
                if (key, mode) in finished:
                    continue
                if stub is not None:  # the three ways meet the same failures, request for request
                    stub.script = competent(fail_rate=rates[index], seed=f"{seed}:{key}",
                                            through_respond=reply == "respond")
                relay.label = f"{mode}:{key}"
                waited, mark = (quota.waited if quota is not None else 0.0), len(relay.seen)
                if mode == "one_shot":
                    room(BRIEF_REQUESTS)
                    line = _one_shot(topic, key, profile.turn_timeout)
                elif mode == "restart":
                    line = _restart(topic, key, profile.turn_timeout, turn_budget=budget * len(STEPS),
                                    clock=clock, rng=rng, room=room)
                else:
                    room(TURN_REQUESTS)
                    line = _durable(topic, key, service=service, store=store)
                line = {"key": key, "mode": mode, "hour_fail_rate": rates[index], **line}
                if quota is not None:
                    line["quota_wait"] = round(quota.waited - waited, 3)
                    line["quota_refused"] = sum(request.status == 429 for request in relay.seen[mark:])
                with (out / "results.jsonl").open("a") as results:
                    results.write(json.dumps(line) + "\n")

    report = build_report(out)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "report.md").write_text(render(report))
    return report


def preflight(profile: Profile, *, upstream: str | None = None) -> tuple[bool, list[str]]:
    """Ask the provider, through the relay, which models it offers. Returns whether the
    profile's model is among them, and the list. With no provider to ask (the built-in
    stub) the answer is yes."""
    target = upstream or profile.upstream
    if target is None:
        return True, []
    check_key(profile)
    key = OFFLINE_KEY if profile.offline else os.environ[profile.key_env]
    with Relay(target) as relay:
        reply = httpx.get(f"{relay.url}/models", headers={"Authorization": f"Bearer {key}"}, timeout=60.0)
    reply.raise_for_status()
    offered = [str(model.get("id")) for model in reply.json().get("data", []) if isinstance(model, dict)]
    return profile.model in offered, offered


# ---- the report --------------------------------------------------------------------------


def _failed_requests(seen: list[dict[str, Any]]) -> dict[str, int]:
    failed = {"429": 0, "other_4xx": 0, "5xx": 0, "no_response": 0}
    for request in seen:
        status = request.get("status")
        if request.get("error") or status is None:
            failed["no_response"] += 1
        elif status == 429:
            failed["429"] += 1
        elif 400 <= status < 500:
            failed["other_4xx"] += 1
        elif status >= 500:
            failed["5xx"] += 1
    return failed


def _failed_by_kind(seen: list[dict[str, Any]]) -> dict[str, int]:
    """How many requests of each kind failed, whatever the failure."""
    failed = Counter(str(request.get("kind")) for request in seen
                     if request.get("error") or request.get("status") is None or request["status"] >= 400)
    return dict(sorted(failed.items()))


def _band(rate: float) -> str:
    return next(name for limit, name in _BANDS if rate < limit)


def build_report(out: Path) -> dict[str, Any]:
    """The report of a run folder, from its result lines, the relay's log and the job store."""
    out = Path(out)
    settings = json.loads((out / "run.json").read_text())
    results = _results(out)
    seen: dict[str, list[dict[str, Any]]] = {}
    for request in _records(out / "relay.jsonl"):
        seen.setdefault(str(request.get("label", "")).partition(":")[0], []).append(request)

    modes: dict[str, Any] = {}
    for mode in settings["modes"]:
        every = [line for line in results if line["mode"] == mode]
        # A plain script that the provider refused for the allowance says nothing about the provider.
        aside = {line["key"] for line in every if mode in _SET_ASIDE and line.get("quota_refused")}
        mine = [line for line in every if line["key"] not in aside]
        requests = [request for request in seen.get(mode, [])
                    if str(request.get("label", "")).partition(":")[2] not in aside]
        completed = sum(line["ok"] for line in mine)
        answered = [request["seconds"] for request in requests if request.get("status") == 200 and not request.get("error")]
        modes[mode] = {
            "briefs": len(mine),
            "set_aside": len(aside),
            "completed": completed,
            "completion_rate": round(completed / len(mine), 4) if mine else None,
            "ended_by": dict(sorted(Counter(str(line["error_type"]) for line in mine if not line["ok"]).items())),
            "turn_attempts": sum(line["turn_attempts"] for line in mine),
            "turns_ok": sum(line["turns_ok"] for line in mine),
            "requests": len(requests),
            "requests_per_completed_brief": round(len(requests) / completed, 1) if completed else None,
            "requests_failed": _failed_requests(requests),
            "requests_failed_by_kind": _failed_by_kind(requests),
            "requests_by_kind": dict(sorted(Counter(str(request.get("kind")) for request in requests).items())),
            "seconds": spread([line["seconds"] - line.get("quota_wait", 0.0) for line in mine if line["ok"]])
            if settings["live"] else None,
            "request_seconds": spread(answered) if settings["live"] else None,
        }
        if mode == "restart":
            modes[mode]["tries"] = sum(line["tries"] for line in mine)
        if mode == "durable":
            modes[mode]["store"] = summarize(out / "jobs.db")

    by_share = []
    if settings["fail"] == "replay":
        for _, name in _BANDS:
            row: dict[str, Any] = {"share_of_requests_failing": name}
            for mode in settings["modes"]:
                mine = [line for line in results if line["mode"] == mode and _band(line["hour_fail_rate"]) == name]
                row[mode] = {"briefs": len(mine), "completed": sum(line["ok"] for line in mine)}
            by_share.append(row)
    return {"settings": settings, "modes": modes, "by_share_of_requests_failing": by_share,
            "quota_wait_seconds": round(sum(line.get("quota_wait", 0.0) for line in results), 3)}


_NAMES = {"one_shot": "plain script", "restart": "script in a retry loop", "durable": "Outlast job"}
_FAIL_WORDS = {
    "none": "no request is made to fail",
    "replay": "each brief meets the failure share of one hour of Cortensor's Portal statistics "
              f"({STATS.name}), in even steps through the week",
}


def _cell(value: Any) -> str:
    return "n/a" if value is None else str(value)


def render(report: dict[str, Any]) -> str:
    """The report as Markdown. Its first line says what was measured and where."""
    settings, modes = report["settings"], report["modes"]
    fail = _FAIL_WORDS.get(settings["fail"]) or (
        f"every request fails with probability {settings['fail'].partition(':')[2]}")
    lines = [
        f"# long_brief: {settings['label']}, model {settings['model']}, {settings['started']}",
        "",
        f"- OpenMinion {settings['openminion']}, lean settings {'on' if settings['lean'] else 'off'}, "
        f"provider: {settings['provider']}.",
        f"- {settings['runs']} briefs of five agent turns each, run as: "
        f"{', '.join(_NAMES[mode] for mode in settings['modes'])}.",
        f"- A turn may be tried {settings['budget']} times in the job; the retry loop may use "
        f"{settings['budget'] * len(STEPS)} turn attempts for a brief; a turn may take {settings['turn_timeout']:.0f} s.",
        "- Every request passed through a counting relay on 127.0.0.1; the numbers of requests are its.",
    ]
    if settings.get("allowance"):
        waited = report["quota_wait_seconds"]
        lines.append(
            f"- Paced to the provider's request allowance: at most {settings['allowance']}. "
            + (f"The run waited {waited_words(waited)} for room; that waiting is left out of the times below."
               if waited >= 1 else "The run did not have to wait for room."))
        aside = sum(modes[mode]["set_aside"] for mode in modes)
        if aside:
            lines.append(f"- {aside} brief{' ' if aside == 1 else 's '}met a refusal for the allowance (429) as a "
                         f"plain script and {'is' if aside == 1 else 'are'} left out of the table.")
    if not settings["live"]:
        lines += [
            f"- Offline: a stub model answers every turn properly. Failures: {fail} (seed {settings['seed']}); "
            f"it answers {'through the respond call' if settings['reply'] == 'respond' else 'in plain text'}.",
            "- Nothing here was timed against a real provider, so no durations are given.",
        ]
    lines += ["", "## Briefs", ""]
    head = ["", *(_NAMES[mode] for mode in modes)]
    rows = [
        ("briefs run", "briefs"), ("briefs finished", "completed"), ("turn attempts", "turn_attempts"),
        ("turns that answered", "turns_ok"), ("model requests", "requests"),
        ("requests per finished brief", "requests_per_completed_brief"),
    ]
    lines += ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for title, name in rows:
        lines.append("| " + " | ".join([title, *(_cell(modes[mode][name]) for mode in modes)]) + " |")
    lines.append("| " + " | ".join(
        ["unfinished briefs ended by", *(", ".join(f"{k}: {v}" for k, v in modes[mode]["ended_by"].items()) or "none"
                                         for mode in modes)]) + " |")
    if settings["live"]:
        for title, name in (("seconds per finished brief", "seconds"), ("seconds per answered request", "request_seconds")):
            cells = [f"p50 {modes[mode][name]['p50']}, p95 {modes[mode][name]['p95']}" if modes[mode][name]["n"] else "n/a"
                     for mode in modes]
            lines.append("| " + " | ".join([title, *cells]) + " |")

    lines += ["", "## Requests that failed", ""]
    kinds = ("429", "other_4xx", "5xx", "no_response")
    lines += ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for kind in kinds:
        lines.append("| " + " | ".join([kind.replace("_", " "), *(str(modes[mode]["requests_failed"][kind]) for mode in modes)]) + " |")
    for title, name in (("requests by kind", "requests_by_kind"), ("failed requests by kind", "requests_failed_by_kind")):
        lines.append("| " + " | ".join(
            [title, *(", ".join(f"{k}: {v}" for k, v in modes[mode][name].items()) or "none" for mode in modes)]) + " |")

    if report["by_share_of_requests_failing"]:
        lines += ["", "## Briefs finished, by how much of the hour's traffic failed", ""]
        lines += ["| " + " | ".join(["share of requests failing", *(_NAMES[mode] for mode in modes)]) + " |",
                  "|" + " --- |" * (len(modes) + 1)]
        for row in report["by_share_of_requests_failing"]:
            cells = [f"{row[mode]['completed']} of {row[mode]['briefs']}" for mode in modes]
            lines.append("| " + " | ".join([row["share_of_requests_failing"], *cells]) + " |")

    if "durable" in modes:
        lines += ["", "# The job store's own record (python -m outlast report)", ""]
        if settings.get("allowance") and settings["live"]:
            lines += ["Times in this part are the store's own: waiting for the allowance is in them.", ""]
        lines.append(render_store(modes["durable"]["store"], seconds=settings["live"]))
    return "\n".join(lines).rstrip() + "\n"
