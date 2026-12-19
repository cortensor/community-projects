"""The benchmark's command line.

    python -m outlast.chaos --jobs 1000 --seeds 1,2,3 --steps 3 --provider replay \\
        --clock-speed 300 --out runs/chaos/<run-id>

Runs every arm against the schedule of every seed, each in a process of its own, and writes
<out>/report.json, <out>/report.md and <out>/seed-<n>/<arm>/result.json.

Exit status: 0, or 1 if an Outlast arm lost, duplicated or wrongly recorded anything, or
2 if a run crashed or the output folder is not empty.

A run during which the machine slept is void (the simulated clock is the machine's clock,
sped up) and is made again. On macOS the machine is asked not to idle-sleep meanwhile.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from outlast.chaos.report import ARM_ORDER, build_report, render_markdown
from outlast.chaos.runner import ARMS, run_one


def _numbers(text: str) -> list[int]:
    return [int(part) for part in text.split(",") if part.strip()]


def _arms(text: str) -> list[str]:
    arms = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [arm for arm in arms if arm not in ARMS]
    if unknown or not arms:
        raise argparse.ArgumentTypeError(f"arms must be among {', '.join(ARMS)}")
    return arms


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m outlast.chaos", description=__doc__.split("\n\n")[0])
    p.add_argument("--jobs", type=int, default=1000, help="jobs per seed")
    p.add_argument("--seeds", type=_numbers, default=[1, 2, 3], help="comma-separated, e.g. 1,2,3")
    p.add_argument("--steps", type=int, default=3, help="model calls per job")
    p.add_argument("--provider", default="replay", help="replay, or fixed:<failure rate>")
    p.add_argument("--clock-speed", type=float, default=300.0,
                   help="simulated seconds per real second (default 300: OpenMinion's stale-job limit of one "
                        "real second then equals the 300 s it ships with)")
    p.add_argument("--hours", type=float, default=137.0,
                   help="simulated hours of jobs and faults (default: every hour with traffic in the replayed week)")
    p.add_argument("--settle-hours", type=float, default=24.0, help="simulated hours allowed afterwards, no faults")
    p.add_argument("--arms", type=_arms, default=list(ARM_ORDER), help="comma-separated; default is all four")
    p.add_argument("--no-faults", action="store_true", help="control run: the same jobs, no faults at all")
    p.add_argument("--parallel", type=int, default=1, help="runs at the same time")
    p.add_argument("--out", type=Path, default=None, help="default: runs/chaos/<UTC time>")
    return p.parse_args(argv)


def _keep_awake() -> subprocess.Popen | None:
    """macOS: hold off idle sleep until this process ends. A closed lid still sleeps; that
    attempt is then void and made again."""
    if sys.platform != "darwin" or not shutil.which("caffeinate"):
        return None
    return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    run_id = args.out.name if args.out else datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or Path("runs") / "chaos" / run_id
    if out.exists() and any(out.iterdir()):
        print(f"{out} is not empty; give this run a folder of its own", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    options = {"jobs": args.jobs, "seeds": args.seeds, "steps": args.steps, "provider": args.provider,
               "clock_speed": args.clock_speed, "hours": args.hours, "settle_hours": args.settle_hours,
               "arms": args.arms, "parallel": args.parallel, "faults": not args.no_faults}
    awake = _keep_awake()
    tasks = [(arm, seed) for seed in args.seeds for arm in args.arms]
    print(f"{len(tasks)} runs ({len(args.seeds)} seeds x {len(args.arms)} arms), {args.parallel} at a time -> {out}",
          flush=True)
    began = time.monotonic()
    results, errors = [], []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=max(1, args.parallel), max_tasks_per_child=1, mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        pending = {
            pool.submit(run_one, arm, seed, jobs=args.jobs, duration=args.hours * 3600.0, out_dir=str(out),
                        faults=not args.no_faults, speed=args.clock_speed, steps=args.steps,
                        provider=args.provider, settle=args.settle_hours * 3600.0): (arm, seed)
            for arm, seed in tasks
        }
        for future in concurrent.futures.as_completed(pending):
            arm, seed = pending[future]
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - one crashed run must not hide the others
                errors.append({"arm": arm, "seed": seed, "error": f"{type(exc).__name__}: {exc}"})
                print(f"seed {seed} {arm}: CRASHED {type(exc).__name__}: {exc}", flush=True)
                continue
            results.append(result)
            shown = ", ".join(f"{count} {name}" for name, count in result["counts"].items() if count)
            again = f", after {len(result['voided_attempts'])} void attempt(s)" if result["voided_attempts"] else ""
            print(f"seed {seed} {arm}: {shown} ({result['wall_seconds']:.0f} s{again})", flush=True)
    if awake is not None:
        awake.terminate()

    report = build_report(results, run_id=run_id, options=options, errors=errors)
    report["wall_seconds"] = round(time.monotonic() - began, 1)
    (out / "report.json").write_text(json.dumps(report, indent=2))
    (out / "report.md").write_text(render_markdown(report))
    print(f"\nreport: {out / 'report.md'}")
    for line in report["violations"]:
        print(f"VIOLATION {line}")
    if errors:
        return 2
    return 1 if report["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
