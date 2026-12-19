"""Run repro.py several times while busy-loop processes keep every CPU occupied.

Answers one question: does the control stay clean, and does the race still show, when the machine is busy?
Run from the repository root: `uv run python repro/concurrent-first-turns-race-on-migrations/under_load.py --runs 10`
Exit 0 = every run exited 0 (race seen, control clean); 1 = otherwise. No key, no network beyond 127.0.0.1.
"""

import argparse
import multiprocessing
import os
import subprocess
import sys
import time
from pathlib import Path

REPRO = Path(__file__).with_name("repro.py")


def burn() -> None:
    while True:
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--burners", type=int, default=os.cpu_count() or 2, help="busy-loop processes (default: one per CPU)")
    args = parser.parse_args()
    burners = [multiprocessing.Process(target=burn, daemon=True) for _ in range(args.burners)]
    for p in burners:
        p.start()
    print(f"{args.burners} busy-loop processes on {os.cpu_count()} CPUs", flush=True)
    codes = []
    try:
        for n in range(1, args.runs + 1):
            started = time.monotonic()
            done = subprocess.run([sys.executable, str(REPRO)], capture_output=True, text=True, check=False)
            codes.append(done.returncode)
            print(f"--- run {n}: exit {done.returncode}, {time.monotonic() - started:.1f} s", flush=True)
            print(done.stdout.rstrip() or done.stderr.strip().splitlines()[-1:], flush=True)
    finally:
        for p in burners:
            p.terminate()
    print(f"runs: {len(codes)}; exit 0 (race seen, control clean): {codes.count(0)}; "
          f"exit 1 (no race seen): {codes.count(1)}; exit 2 (control failed): {codes.count(2)}; other: "
          f"{len(codes) - codes.count(0) - codes.count(1) - codes.count(2)}")
    return 0 if codes and all(c == 0 for c in codes) else 1


if __name__ == "__main__":
    sys.exit(main())
