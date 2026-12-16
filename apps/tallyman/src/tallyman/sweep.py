"""Verify every issue with a label: K parallel slots, one watched worker process per issue.

Each issue runs as `tallyman verify N --delegate` in its own process, so one stuck provider call cannot stall
the sweep: the worker gets a wall-clock budget and is killed (with its probe processes) when it overruns.
Issue N always runs in slot N % K, whose openminion data root keeps that issue's session across releases.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import github, store
from .models import Verdict

Log = Callable[[str], None]
WORKER_BUDGET = int(os.environ.get("TALLYMAN_WORKER_SECONDS", "2700"))


def slot_root(i: int) -> Path:
    return Path(os.environ.get("TALLYMAN_SLOTS_DIR", Path.cwd() / ".openminion-slots")) / str(i)


def _prepare_slot(i: int) -> Path:
    root = slot_root(i)
    root.mkdir(parents=True, exist_ok=True)
    src = Path(os.environ.get("TALLYMAN_CONFIG", Path.cwd() / ".openminion" / "agents.json"))
    if src.exists():
        from .config import retarget
        retarget(src, root)
    return root


def _kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.killpg(pid, 9)
        except Exception:
            pass


def _run_issue(n: int, slot: int, model: str | None, linux: bool, fresh: bool, log: Log,
               against_dev: bool = False) -> str:
    root = slot_root(slot)
    env = dict(os.environ, OPENMINION_HOME=str(root), OPENMINION_DATA_ROOT=str(root),
               TALLYMAN_CONFIG=str(root / "agents.json"))
    cmd = [sys.executable, "-m", "tallyman.cli", "verify", str(n), "--delegate"]
    cmd += (["--model", model] if model else []) + (["--linux"] if linux else []) + (["--fresh"] if fresh else [])
    cmd += ["--against-dev"] if against_dev else []
    logs = store.results_dir(n) / "worker.log"
    with logs.open("w", encoding="utf-8") as fh:
        kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        p = subprocess.Popen(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT, **kw)
        try:
            p.wait(timeout=WORKER_BUDGET)
        except subprocess.TimeoutExpired:
            _kill_tree(p.pid)
            p.wait()
            case = store.read_case(n)
            if case:
                v = Verdict(issue=n, verdict="PROBE_ERROR", r_prev=case.r_prev, r_fix=case.r_fix,
                            reasons=[f"worker exceeded its {WORKER_BUDGET}s budget and was stopped"])
                store.write_json(store.results_dir(n) / "verdict.json", v)
            log(f"#{n}: worker killed after {WORKER_BUDGET}s")
    v = store.read_verdict(n)
    verdict = v.verdict if v else "PROBE_ERROR"
    log(f"#{n} [slot {slot}]: {verdict}")
    return verdict


def run_sweep(*, label: str, limit: int, model: str | None, linux: bool, only: list[int] | None, log: Log,
              shards: int | None = None, fresh: bool = False, reverse: bool = False,
              against_dev: bool = False) -> dict[int, str]:
    issues = sorted(set(only or github.issues_with_label(label)), reverse=reverse)
    if limit:
        issues = issues[:limit]
    slots = max(1, shards or int(os.environ.get("TALLYMAN_SHARDS", "3")))
    for i in range(slots):
        _prepare_slot(i)
    log(f"sweep: {len(issues)} issues across {slots} slot(s), {WORKER_BUDGET}s per issue")
    started = time.time()
    by_slot: dict[int, list[int]] = {i: [n for n in issues if n % slots == i] for i in range(slots)}
    result: dict[int, str] = {}

    def drain(slot: int) -> None:
        for n in by_slot[slot]:
            done = store.read_verdict(n)
            if done and not fresh and done.verdict != "PROBE_ERROR" and store.read_probe(n):
                result[n] = done.verdict  # another sweep already authored and ran this one
                continue
            result[n] = _run_issue(n, slot, model, linux, fresh, log, against_dev)

    with ThreadPoolExecutor(max_workers=slots) as pool:
        list(pool.map(drain, range(slots)))
    counts = Counter(result.values())
    summary = {"label": label, "issues": len(issues), "seconds": round(time.time() - started), "model": model,
               "counts": dict(counts), "verdicts": {str(k): v for k, v in sorted(result.items())}}
    store.write_json(store.results_root() / "sweep.json", summary)
    log("sweep done: " + json.dumps(dict(counts)))
    return result
