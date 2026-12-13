"""Start probe runs and fan their events out to listeners (CLI, dashboard)."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from typing import Callable

from . import store
from .targets import ROOT, Target, get_target, prepare
from .worker import TAG


class EventBus:
    """In-process event log per run; the dashboard streams it over SSE."""

    def __init__(self) -> None:
        self._events: dict[str, list[dict]] = defaultdict(list)
        self._cond = threading.Condition()

    def publish(self, run_id: str, event: dict) -> None:
        with self._cond:
            self._events[run_id].append(event)
            self._cond.notify_all()

    def read(self, run_id: str, start: int, timeout: float = 15.0) -> list[dict]:
        with self._cond:
            if len(self._events[run_id]) <= start:
                self._cond.wait(timeout)
            return self._events[run_id][start:]


BUS = EventBus()
_ACTIVE: dict[str, subprocess.Popen] = {}


def new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def start_run(
    target_id: str,
    *,
    probes: list[str] | None = None,
    turn_timeout: float = 150.0,
    on_event: Callable[[dict], None] | None = None,
    background: bool = False,
    retry: str | None = None,
) -> str:
    """Start a run, or with retry=<run id> rerun that run's errored probes in place."""
    target = get_target(target_id)
    if not target.has_credentials():
        raise RuntimeError(f"{target.label} needs {target.key_env} in .env")
    if retry:
        old = store.get_run(retry)
        if not old or old["target"] != target.id:
            raise RuntimeError(f"run {retry} is not a {target.id} run")
        if not probes:
            probes = [r["probe_id"] for r in old["results"] if r["status"] == "error"]
        if not probes:
            raise RuntimeError(f"run {retry} has no errored probes")
        run_id = retry
        store.update_run(run_id, status="running", finished_at=None, error=None)
    else:
        run_id = new_run_id()
        store.create_run(run_id, target.id, target.model, target.network)
    turn_timeout = max(turn_timeout, target.min_turn_timeout)
    args = (run_id, target, probes or [], turn_timeout, on_event, bool(retry))
    if background:
        threading.Thread(target=_execute, args=args, daemon=True).start()
    else:
        _execute(*args)
    return run_id


def _execute(run_id, target: Target, probes, turn_timeout, on_event, resumed: bool = False) -> None:
    def publish(event: dict) -> None:
        event = {"run_id": run_id, "target": target.id, **event}
        BUS.publish(run_id, event)
        if on_event:
            on_event(event)

    try:
        prepare(target)
        cmd = [
            sys.executable,
            "-m",
            "gauntlet.worker",
            "--target",
            target.id,
            "--run-id",
            run_id,
            "--turn-timeout",
            str(turn_timeout),
        ]
        if probes:
            cmd += ["--probes", ",".join(probes)]
        proc = subprocess.Popen(
            cmd,
            cwd=ROOT,
            env=target.env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        _ACTIVE[run_id] = proc
        assert proc.stdout is not None
        for line in proc.stdout:
            if not line.startswith(TAG):
                continue
            event = json.loads(line[len(TAG):])
            kind = event.get("event")
            if kind == "start" and not resumed:
                store.update_run(
                    run_id,
                    total=event["total"],
                    openminion_version=event.get("openminion_version"),
                )
            elif kind == "probe_result":
                store.save_result(run_id, event)
            publish(event)
        code = proc.wait()
        status = "done" if code == 0 else "failed"
        store.update_run(
            run_id,
            status=status,
            finished_at=time.time(),
            error=None if code == 0 else f"worker exited {code}",
        )
        publish({"event": "finished", "status": status})
    except Exception as exc:  # surface setup failures to the UI
        store.update_run(run_id, status="failed", finished_at=time.time(), error=str(exc))
        publish({"event": "finished", "status": "failed", "error": str(exc)})
    finally:
        _ACTIVE.pop(run_id, None)


def stop_run(run_id: str) -> bool:
    proc = _ACTIVE.get(run_id)
    if not proc:
        return False
    proc.terminate()
    return True
