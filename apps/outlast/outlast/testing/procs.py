"""Start, kill, suspend and resume real child processes in tests and in the benchmark."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import threading
import time
from collections import deque

_LIVE: list[Proc] = []
_READY = re.compile(r"^(?:port (\d+)|ready)\s*$")


class Proc:
    def __init__(self, popen: subprocess.Popen) -> None:
        self.popen = popen
        self.pid = popen.pid
        self.port: int | None = None
        self.ready = False
        self.lines: deque[str] = deque(maxlen=400)
        self._port_seen = threading.Event()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.popen.stdout is not None
        for line in self.popen.stdout:
            self.lines.append(line.rstrip("\n"))
            match = _READY.match(line)
            if match and not self.ready:
                self.port = int(match.group(1)) if match.group(1) else None
                self.ready = True
                self._port_seen.set()
        self._port_seen.set()

    def wait_ready(self, timeout: float) -> None:
        self._port_seen.wait(timeout)
        if not self.ready:
            raise RuntimeError(f"child did not report 'port <n>' or 'ready':\n{self.output()}")

    def output(self) -> str:
        return "\n".join(self.lines)

    def alive(self) -> bool:
        return self.popen.poll() is None

    @property
    def exit_code(self) -> int | None:
        """None while it runs; negative when a signal ended it (-9 for SIGKILL)."""
        return self.popen.poll()

    def _signal(self, sig: int) -> None:
        if self.alive():
            try:
                os.kill(self.pid, sig)
            except ProcessLookupError:
                pass

    def kill(self) -> None:
        """SIGKILL and wait: no cleanup code in the child runs."""
        self._signal(signal.SIGCONT)
        self._signal(signal.SIGKILL)
        self.popen.wait()

    def terminate(self) -> None:
        self._signal(signal.SIGTERM)

    def suspend(self) -> None:
        self._signal(signal.SIGSTOP)

    def resume(self) -> None:
        self._signal(signal.SIGCONT)

    def wait_exit(self, timeout: float) -> int | None:
        try:
            return self.popen.wait(timeout)
        except subprocess.TimeoutExpired:
            return None


def spawn(
    args: list[str],
    env: dict[str, str] | None = None,
    *,
    wait_ready: bool = True,
    timeout: float = 30.0,
) -> Proc:
    """Start a child. By default wait until it prints "port <n>" or "ready" on its own line."""
    popen = subprocess.Popen(
        args,
        env={**os.environ, **(env or {}), "PYTHONUNBUFFERED": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    proc = Proc(popen)
    _LIVE.append(proc)
    if wait_ready:
        try:
            proc.wait_ready(timeout)
        except RuntimeError:
            proc.kill()
            raise
    return proc


def kill_all() -> None:
    while _LIVE:
        _LIVE.pop().kill()


def wait_until(predicate, timeout: float = 10.0, interval: float = 0.05, message: str = "condition"):
    """Poll `predicate` until it returns something truthy; return that value."""
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise TimeoutError(f"timed out after {timeout}s waiting for {message}")
        time.sleep(interval)
