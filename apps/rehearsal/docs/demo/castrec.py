"""Record a real terminal session as an asciicast v2 file (the format asciinema uses).

    python docs/demo/castrec.py OUT.cast [--cols 118 --rows 34] -- rehearse check examples/skills/plan-checkpoints

The command runs in a pseudo-terminal exactly as typed; every byte it prints is stored with its time.
The prompt line with the command is written first, typed out at a steady pace, so the video shows what ran.
"""

from __future__ import annotations

import argparse
import json
import os
import pty
import select
import shlex
import subprocess
import sys
import time


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--cols", type=int, default=118)
    ap.add_argument("--rows", type=int, default=34)
    ap.add_argument("--prompt", default="$ ")
    ap.add_argument("--show", default=None, help="command line to show (default: the command itself)")
    ap.add_argument("--env", action="append", default=[], help="KEY=VALUE for the command (not shown)")
    argv = sys.argv[1:]
    if "--" not in argv:
        ap.error("put the command after --")
    cut = argv.index("--")
    a = ap.parse_args(argv[:cut])
    cmd = argv[cut + 1:]
    shown = a.show or shlex.join(cmd)

    env = dict(os.environ, COLUMNS=str(a.cols), LINES=str(a.rows), TERM="xterm-256color", FORCE_COLOR="1")
    env.update(kv.split("=", 1) for kv in a.env)
    events: list[list] = []
    t0 = time.monotonic()

    def emit(data: str, at: float | None = None) -> None:
        events.append([round((time.monotonic() - t0) if at is None else at, 4), "o", data])

    emit(a.prompt, 0.0)
    for i, ch in enumerate(shown):                       # typed at ~30 characters a second
        emit(ch, 0.4 + i / 30)
    emit("\r\n", 0.6 + len(shown) / 30)
    typed = 0.6 + len(shown) / 30

    master, slave = pty.openpty()
    import fcntl
    import struct
    import termios
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", a.rows, a.cols, 0, 0))
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True)
    os.close(slave)
    decoder = __import__("codecs").getincrementaldecoder("utf-8")("replace")
    while True:
        ready, _, _ = select.select([master], [], [], 0.2)
        if ready:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            emit(decoder.decode(chunk), typed + (time.monotonic() - started))
        elif proc.poll() is not None:
            break
    proc.wait()
    tail = decoder.decode(b"", final=True)
    if tail:
        emit(tail, typed + (time.monotonic() - started))
    os.close(master)

    header = {"version": 2, "width": a.cols, "height": a.rows, "timestamp": int(time.time()),
              "title": shown, "env": {"TERM": "xterm-256color"}, "exit_code": proc.returncode}
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(header) + "\n")
        for ev in sorted(events, key=lambda e: e[0]):
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print(f"recorded {a.out}: exit {proc.returncode}, {events[-1][0]:.0f} s", file=sys.stderr)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
