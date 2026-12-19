"""Profile of reader turns (ADR 0021): model wait against CPU against steps, and throughput for N workers.

Runs the real reader code (`agents.read_threads`, one runtime per worker) on the synthetic fixture, with every model
answer served from `fixtures/recorded/` by the replay server. No key, no network, no spend. The server holds each
answer back for `[profile] latency_ms`, standing in for the provider; with 0 the turn is pure local work.
Each fixture thread is read `rounds` times, each time in its own session, so there are enough turns to fill
every worker. Each worker count runs `repeats` times, interleaved, and the summary gives the range. Writes one JSON object (counts and seconds only) to stdout.

    uv run python scripts/turn_profile.py                 # values from config/ops.toml [profile]
    uv run python scripts/turn_profile.py --workers 4 8 --rounds 2 --latency-ms 0
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import platform
import statistics
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from followthrough import agents, config, coverage, replay
from followthrough.spend import Spend

ROOT = Path(__file__).resolve().parents[1]


class SlowReplay(replay.ReplayServer):
    """Replay server that waits `latency_s` before every answer and counts the time it spent."""

    def __init__(self, store: replay.Store, cfg: dict[str, Any], latency_s: float) -> None:
        super().__init__(replay.SERVE, store, cfg)
        self.latency_s = latency_s
        self.busy_s = 0.0
        self.in_flight = self.max_in_flight = 0
        self._busy_lock = threading.Lock()

    def handle(self, path: str, body: bytes, headers: Any) -> tuple[int, str, bytes]:
        start = time.perf_counter()
        with self._busy_lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        time.sleep(self.latency_s)
        answer = super().handle(path, body, headers)
        with self._busy_lock:
            self.in_flight -= 1
            self.busy_s += time.perf_counter() - start
        return answer


def _unique_sessions() -> Any:
    """thread_session_id that gives every turn its own session, so a thread read twice starts afresh."""
    counter = itertools.count()
    lock = threading.Lock()

    def session(sweep_session: str, number: int) -> str:
        with lock:
            return f"{sweep_session}:{number}:{next(counter)}"

    return session


def profile(workers: int, rounds: int, latency_ms: float) -> dict[str, Any]:
    snapshot = json.loads((ROOT / config.load("policy")["sweep"]["fixture"]).read_text(encoding="utf-8"))
    now = datetime.fromisoformat(snapshot["fixture"]["now"].replace("Z", "+00:00"))
    numbers, _ = coverage.split(snapshot, config.load("policy"), [t["number"] for t in snapshot["threads"]], now)
    cfg = dict(config.load("replay"))
    models = {**config.load("models"), "max_concurrency": workers}
    server = SlowReplay(replay.Store(ROOT / cfg["dir"]), cfg, latency_ms / 1000)
    saved = {name: os.environ.get(name) for name in (models["key_env"], cfg["base_url_env"])}
    original = agents.thread_session_id
    with tempfile.TemporaryDirectory() as tmp, server:
        os.environ.setdefault(models["key_env"], cfg["placeholder_key"])
        os.environ[cfg["base_url_env"]] = server.base_url
        agents.thread_session_id = _unique_sessions()
        try:
            root = Path(tmp)
            path = agents.write_agents_json(root, models)
            spend = Spend(root, agents.session_id(snapshot["repo"], now), budget={**config.load("budget"),
                                                                                  "usd_max_per_sweep": 1e9})
            cpu0, wall0 = time.process_time(), time.perf_counter()
            report = agents.read_threads(snapshot, numbers * rounds, config_path=path, spend=spend, now=now,
                                         models=models)
            cpu, wall = time.process_time() - cpu0, time.perf_counter() - wall0
        finally:
            agents.thread_session_id = original
            for name, value in saved.items():
                os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
    turns = report.outcomes
    durations = sorted(int(o.stats.get("duration_ms") or 0) / 1000 for o in turns)
    llm = sum(int(o.stats.get("llm_calls") or 0) for o in turns)
    tools = sum(int(o.stats.get("tool_calls") or 0) for o in turns)
    n = len(turns) or 1
    return {
        "workers": workers, "turns": len(turns), "ok": sum(1 for o in turns if o.checked is not None),
        "replay_misses": len(server.tally.misses), "wall_s": round(wall, 1),
        "model_requests_in_flight": {"max": server.max_in_flight, "mean": round(server.busy_s / wall, 2)},
        "turns_per_min": round(len(turns) / wall * 60, 2),
        "readings_per_min": round(sum(1 for o in turns if o.checked is not None) / wall * 60, 2),
        "turn_s_median": durations[len(durations) // 2] if durations else None,
        "turn_s_max": durations[-1] if durations else None,
        "per_turn": {"model_wait_s": round(server.busy_s / n, 2), "cpu_s": round(cpu / n, 2),
                     "llm_calls": round(llm / n, 1), "tool_calls": round(tools / n, 1)},
    }


def summary(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per worker count: lowest, median and highest readings per minute, and failed turns of each run."""
    out = []
    for workers in dict.fromkeys(r["workers"] for r in runs):
        mine = [r for r in runs if r["workers"] == workers]
        rates = [r["readings_per_min"] for r in mine]
        out.append({"workers": workers, "runs": len(mine), "readings_per_min": {
            "min": min(rates), "median": round(statistics.median(rates), 2), "max": max(rates)},
            "failed_turns": [r["turns"] - r["ok"] for r in mine], "turns_per_run": [r["turns"] for r in mine]})
    return out


def main() -> int:
    cfg = config.load("ops")["profile"]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, nargs="+", default=cfg["workers"])
    parser.add_argument("--rounds", type=int, default=cfg["rounds"])
    parser.add_argument("--repeats", type=int, default=cfg["repeats"])
    parser.add_argument("--latency-ms", type=float, default=cfg["latency_ms"])
    args = parser.parse_args()
    runs = []
    for workers in [w for _ in range(args.repeats) for w in args.workers]:
        load = round(os.getloadavg()[0], 2)
        runs.append({**profile(workers, args.rounds, args.latency_ms), "load_1m_before": load})
        print(json.dumps(runs[-1]), file=sys.stderr, flush=True)
    print(json.dumps({
        "measured_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
        "followthrough": version("followthrough"), "openminion": version("openminion"),
        "python": platform.python_version(), "cpus": len(os.sched_getaffinity(0)),
        "latency_ms": args.latency_ms, "rounds": args.rounds, "summary": summary(runs), "runs": runs}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
