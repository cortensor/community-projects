"""Unattended bench run for a slow or saturated upstream: wait for capacity, resume, stop clean.

Meant for a scheduler (cron, Windows Task Scheduler) at off-peak hours:

    python scripts/overnight.py --models portal/gemma4 --out runs/bench/portal-gemma4
    python scripts/overnight.py --trust runs/trust-gate-2 --config runs/trust.json   # trust gate instead

* exits at once if a gateway already listens on the configured port (another run is active);
* probes the upstream models and waits (up to --wait minutes) until at least two answer;
* starts its own gateway, runs the bench one task at a time, and skips tasks that already
  have results for both arms, so an interrupted night resumes where it stopped;
* stops its gateway and appends a line per step to runs/overnight.log.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
TASKS = ["long_answer", "tool_single", "typed_args", "approval", "structured", "tool_chain", "subagent"]
PROBE_MODELS = ("oss-20b", "qwen", "gemma4")


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with (ROOT / "runs" / "overnight.log").open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def port_busy(listen: str) -> bool:
    host, port = listen.rsplit(":", 1)
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((host, int(port))) == 0


def probe() -> dict:
    key = os.environ.get("CORTENSOR_API_KEY", "")

    def one(model: str):
        try:
            r = httpx.post("https://api.cortensor.app/v1/chat/completions", timeout=180,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "Say ok"}]})
            return r.status_code
        except httpx.HTTPError as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(len(PROBE_MODELS)) as pool:
        return dict(zip(PROBE_MODELS, pool.map(one, PROBE_MODELS)))


def done_tasks(out: Path, alias: str) -> set[str]:
    """Tasks with a result on both arms already."""
    per_arm = []
    for arm in ("raw", "andal"):
        f = out / f"{alias.replace('/', '-')}__{arm}.jsonl"
        lines = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
        per_arm.append({json.loads(l)["task"] for l in lines if l.strip()})
    return per_arm[0] & per_arm[1]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--models", default="portal/gemma4")
    p.add_argument("--out", default="runs/bench/portal-gemma4")
    p.add_argument("--config", default="andal.json")
    p.add_argument("--tasks", nargs="*", default=TASKS)
    p.add_argument("--turn-timeout", default="1800")
    p.add_argument("--wait", type=int, default=180, help="minutes to wait for capacity")
    p.add_argument("--trust", metavar="OUT", help="run examples/trust_gate_live.py into OUT instead of the bench")
    a = p.parse_args()
    os.chdir(ROOT)
    (ROOT / "runs").mkdir(exist_ok=True)
    andal = str(Path(sys.executable).with_name("andal.exe" if os.name == "nt" else "andal"))
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8-sig")) if Path(a.config).exists() else {}
    listen = cfg.get("listen", "127.0.0.1:8787")
    if port_busy(listen):
        log(f"gateway already running on {listen}: another run is active, nothing to do")
        return 0
    if not os.environ.get("CORTENSOR_API_KEY"):
        log("CORTENSOR_API_KEY is not set: nothing to probe")
        return 2
    deadline = time.time() + a.wait * 60
    while True:
        res = probe()
        log(f"probe {res}")
        if sum(v == 200 for v in res.values()) >= 2:
            break
        if time.time() > deadline:
            log("no capacity within the wait window; try again later")
            return 1
        time.sleep(300)
    gw = subprocess.Popen([andal, "--config", a.config, "gateway"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(30):
            try:
                httpx.get(f"http://{listen}/health", timeout=2).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(1)
        if a.trust:  # resumable on its own: scenarios already in OUT/receipts.jsonl are skipped
            log(f"trust gate -> {a.trust}: start")
            r = subprocess.run([sys.executable, "examples/trust_gate_live.py", f"http://{listen}/v1", a.trust],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            for line in r.stdout.splitlines():
                if " via " in line or line.startswith("**Panel"):
                    log(line)
            return 0
        out = Path(a.out)
        for task in a.tasks:
            if task in done_tasks(out, a.models):
                log(f"{task}: already done, skipped")
                continue
            log(f"{task}: start")
            env = dict(os.environ, ANDAL_TURN_TIMEOUT=a.turn_timeout)
            r = subprocess.run([andal, "--config", a.config, "bench", "--models", a.models, "--tasks", task,
                                "--runs", "1", "--out", a.out], env=env, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            for line in r.stdout.splitlines():
                if line.startswith("["):
                    log(line)
    finally:
        gw.terminate()
        log("gateway stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
