"""#783 brain: the per-loop read cache keeps serving stale results after writes it does not recognise.

Bug signal: on a real LoopCache, a cached code.grep survives file.write, a cached file.read survives
exec.run, or a cached file.read survives file.write with the `filename` alias.
Fixed: all three cached reads are gone after the write (positive control: file.read -> file.write path).
Source: written from issue text (the issue's unit-probe table).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from types import SimpleNamespace

from openminion.modules.brain.loop.tools.cache import LoopCache


def ok():
    return SimpleNamespace(action_result=SimpleNamespace(status="success"), job=None)


def invalidate(cache, name, args):
    if hasattr(cache, "invalidate_for_tool"):
        cache.invalidate_for_tool(name, args, ok())
    else:
        cache.invalidate_for_write(name, args)


def stale(read, read_args, write, write_args):
    cache = LoopCache()
    cache.put(read, read_args, ok())
    if cache.get(read, read_args) is None:
        raise SystemExit(f"setup: {read} was not cached")
    invalidate(cache, write, write_args)
    return cache.get(read, read_args) is not None


if stale("file.read", {"path": "a.py"}, "file.write", {"path": "a.py"}):
    print("control failed: file.read survived file.write on the same path")
    sys.exit(3)

cases = {
    "grep->file.write": stale("code.grep", {"pattern": "needle"}, "file.write", {"path": "a.py"}),
    "read->exec.run": stale("file.read", {"path": "c.py"}, "exec.run", {"cmd": "echo x > c.py"}),
    "read->write(filename)": stale("file.read", {"path": "d.py"}, "file.write", {"filename": "d.py"}),
}
still = [k for k, v in cases.items() if v]
if still:
    print(f"BUG: stale entries still served: {still}")
    sys.exit(1)
print(f"FIXED: all invalidated {list(cases)}")
sys.exit(0)
