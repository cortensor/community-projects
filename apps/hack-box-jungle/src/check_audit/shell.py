"""Run a program that handles a stranger's files: with a time limit and an output limit."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

MAX_OUTPUT = 60 * 1024 * 1024


def run_capped(
    command: list[str], *, timeout: float, limit: int = MAX_OUTPUT, cwd: Path | None = None, env: dict | None = None
) -> subprocess.CompletedProcess[str]:
    """Like subprocess.run, but a program that writes without end is stopped."""

    process = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    parts: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}
    full = threading.Event()

    def read(name: str) -> None:
        stream = getattr(process, name)
        while chunk := stream.read1(65536):
            parts[name] += chunk
            if len(parts[name]) > limit:
                full.set()
                process.kill()
                return

    readers = [threading.Thread(target=read, args=(name,), daemon=True) for name in parts]
    for reader in readers:
        reader.start()
    try:
        code = process.wait(timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    finally:
        for reader in readers:
            reader.join(5)
    out, err = (bytes(parts[name][:limit]).decode("utf-8", "replace") for name in ("stdout", "stderr"))
    return subprocess.CompletedProcess(command, 1 if full.is_set() else code, out, err)
