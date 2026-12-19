"""Concurrent first turns on a fresh SQLite home race on its schema migrations.

Two cases, each on a fresh home and repeated `ROUNDS` times:
- one runtime: `WORKERS` threads run their FIRST turn at once on one new `APIRuntime`;
- several runtimes: `WORKERS` threads each build an `APIRuntime` on the same new SQLite file at once.
Control: the same turns after one sequential warm-up turn, and runtimes built and given their first turn one after
another (one lock held from the build to the end of the first turn).

The local model answers every request at once; no key, only 127.0.0.1.
Run from the repository root: `uv run python repro/concurrent-first-turns-race-on-migrations/repro.py`
Each round runs in its own child process with its own temporary folder: a round that crashes the interpreter is
counted as a failure of its case, and the cases after it still run.
Exit 0 = a race still fails at least one case while the control is clean; 1 = no failure seen (fixed upstream,
or not hit in these rounds); 2 = the control failed.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openminion import Agent, APIRuntime  # noqa: E402

from fake_messages import FakeMessages, Home, text_reply  # noqa: E402

WORKERS = 4
ROUNDS = 3
ROUND_TIMEOUT_S = 900  # 16 busy-loop processes on two CPUs: 749 s for all 12 rounds, about 60 s each


def short(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:90]}"


def run_turn(agent: Agent, session_id: str) -> str:
    try:
        result = agent.run("Say done.", session_id=session_id, timeout_seconds=120)
        return result.run_state
    except Exception as exc:  # noqa: BLE001 - the error text is the finding
        return short(exc)


def one_runtime(warm_up: bool) -> Counter:
    fake = FakeMessages(text_reply("done"))
    try:
        with Home(fake.base_url) as config_path:
            runtime = APIRuntime.from_config_path(config_path, logging_mode="interactive")
            try:
                agents = [Agent(runtime=runtime, name=f"worker-{i}") for i in range(WORKERS)]
                if warm_up:
                    run_turn(agents[0], "warm-up")
                with ThreadPoolExecutor(WORKERS) as pool:
                    return Counter(pool.map(lambda ia: run_turn(ia[1], f"s-{ia[0]}"), enumerate(agents)))
            finally:
                runtime.close()
    finally:
        fake.close()


def many_runtimes(sequential: bool) -> Counter:
    fake = FakeMessages(text_reply("done"))
    lock = threading.Lock()
    try:
        with Home(fake.base_url) as config_path:
            def build_and_run(i: int) -> str:
                try:
                    runtime = APIRuntime.from_config_path(config_path, logging_mode="interactive")
                except Exception as exc:  # noqa: BLE001
                    return "build: " + short(exc)
                try:
                    return run_turn(Agent(runtime=runtime, name=f"worker-{i}"), f"s-{i}")
                finally:
                    runtime.close()

            def start_up(i: int) -> str:
                # The control holds one lock from the build to the end of the first turn, because a first turn can
                # still run migrations; a lock around the build alone would leave the first turns overlapping.
                if not sequential:
                    return build_and_run(i)
                with lock:
                    return build_and_run(i)
            with ThreadPoolExecutor(WORKERS) as pool:
                return Counter(pool.map(start_up, range(WORKERS)))
    finally:
        fake.close()


CASES = (("one runtime, concurrent first turns", lambda: one_runtime(warm_up=False), False),
         ("one runtime, warm-up turn first (control)", lambda: one_runtime(warm_up=True), True),
         ("several runtimes built at once on one file", lambda: many_runtimes(sequential=False), False),
         ("several runtimes built one after another (control)", lambda: many_runtimes(sequential=True), True))


def one_round(index: int) -> Counter:
    """Run one round of one case in a child process, so a crash in a raced case cannot stop the controls."""
    with tempfile.TemporaryDirectory(prefix="om-repro-round-") as tmp:
        try:
            done = subprocess.run([sys.executable, __file__, "--round", str(index)], capture_output=True, text=True,
                                  check=False, env={**os.environ, "TMPDIR": tmp}, timeout=ROUND_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return Counter({f"round process stopped after {ROUND_TIMEOUT_S} s": 1})
    if done.returncode == 0 and done.stdout.strip():
        return Counter(json.loads(done.stdout.strip().splitlines()[-1]))
    how = f"signal {-done.returncode}" if done.returncode < 0 else f"exit {done.returncode}"
    return Counter({f"round process crashed ({how})": 1})


def main() -> int:
    raced = control_failed = False
    for index, (label, _, is_control) in enumerate(CASES):
        total = Counter()
        for _ in range(ROUNDS):
            total.update(one_round(index))
        failed = sum(n for state, n in total.items() if state != "completed")
        print(f"[{label}] {ROUNDS} rounds x {WORKERS} turns: {dict(total)}", flush=True)
        if is_control and failed:
            control_failed = True
        elif failed:
            raced = True
    if control_failed:
        return 2
    return 0 if raced else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--round"]:
        print(json.dumps(CASES[int(sys.argv[2])][1]()))
        sys.exit(0)
    sys.exit(main())
