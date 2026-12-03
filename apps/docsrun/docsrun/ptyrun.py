"""Run a bash script in a pseudo-terminal whose input stays open and empty; print what it shows; exit with its code.

Used by PageSandbox.run_tty: a reader's terminal before they type anything. The caller's timeout ends a command that
waits for input.
"""
import os
import pty
import sys


def main() -> int:
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("bash", ["bash", "-c", sys.argv[1]])
    out = sys.stdout.buffer
    while True:
        try:
            data = os.read(fd, 4096)
        except OSError:  # EIO: the child closed the terminal
            break
        if not data:
            break
        out.write(data)
        out.flush()
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status >> 8


if __name__ == "__main__":
    raise SystemExit(main())
