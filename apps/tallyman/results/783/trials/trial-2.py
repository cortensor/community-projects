#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #783 (brain per-loop read cache).

Contract: the per-loop read cache (modules/brain/loop/tools/cache.py) must not
serve stale read results after writes it does not recognise.

  R_PREV = 0.1.23 -> negative control (stale reads are served)
  R_FIX  = 0.1.24 -> first release containing merged fix PR #786
"""
from __future__ import annotations

import importlib
import inspect
import json
import pathlib


# ---------------------------------------------------------------- cache module
def _load_cache_module():
    errors = []
    for name in (
        "openminion.modules.brain.loop.tools.cache",
        "brain.loop.tools.cache",
        "modules.brain.loop.tools.cache",
    ):
        try:
            mod = importlib.import_module(name)
        except Exception as exc:
            errors.append("%s: %s" % (name, exc))
            continue
        if hasattr(mod, "LoopCache"):
            return mod
        errors.append("%s: no LoopCache" % name)
    raise RuntimeError("cannot import LoopCache: " + "; ".join(errors))


CACHE_MOD = _load_cache_module()
LoopCache = CACHE_MOD.LoopCache


# ------------------------------------------------- duck-typed tool envelopes
class _ActionResult:
    def __init__(self, status="success"):
        self.status = status
        self.message = ""


class _ToolResult:
    def __init__(self, status="success", job=None, output="ok"):
        self.action_result = _ActionResult(status)
        self.job = job
        self.output = output
        self.error = None if status == "success" else "boom"


OK_RESULT = _ToolResult()


def _invalidate(cache, tool_name, args, result):
    """Call whichever invalidation entry point this release exposes."""
    fn = None
    for attr in ("invalidate_for_tool", "invalidate_for_write"):
        candidate = getattr(cache, attr, None)
        if callable(candidate):
            fn = candidate
            break
    if fn is None:
        raise RuntimeError("LoopCache exposes no invalidation API")
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}
    positional = [
        p
        for p in params.values()
        if p.name != "self"
        and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    variadic = any(p.kind == p.VAR_POSITIONAL for p in params.values())
    if variadic or len(positional) >= 3:
        return fn(tool_name, args, result)
    if len(positional) == 2:
        return fn(tool_name, args)
    return fn(tool_name)


def _put(cache, tool, args, result=OK_RESULT):
    try:
        cache.put(tool, args, result)
    except TypeError:
        cache.put(tool, args)


def _cached(cache, tool, args):
    return cache.get(tool, args) is not None


def _module_source(candidates):
    for dotted in candidates:
        try:
            mod = importlib.import_module(dotted)
            path = pathlib.Path(mod.__file__)
            return dotted, path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
    return None, None


# ------------------------------------------------------------------- reporting
def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > 300:
        obs = obs[:297] + "..."
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": obs,
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        ),
        flush=True,
    )


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:
        ok, observed = False, "exception: %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------- checks
def c_pathless_read(tool, args):
    def fn():
        cache = LoopCache()
        _put(cache, tool, args, OK_RESULT)
        if not _cached(cache, tool, args):
            return False, "%s not cached (setup)" % tool
        _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
        if _cached(cache, tool, args):
            return False, "%s still served after file.write a.py" % tool
        return True, "%s dropped after file.write a.py" % tool

    return fn


def c_exec_write():
    def fn():
        cache = LoopCache()
        read_args = {"path": "c.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "file.read c.py not cached (setup)"
        _invalidate(cache, "exec.run", {"cmd": "echo x > c.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "exec.run left cached file.read c.py stale"
        return True, "exec.run invalidated cached file.read c.py"

    return fn


def c_alias(aliases):
    def fn():
        stale = []
        for alias in aliases:
            cache = LoopCache()
            read_args = {"path": "d.py"}
            _put(cache, "file.read", read_args, OK_RESULT)
            _invalidate(cache, "file.write", {alias: "d.py"}, OK_RESULT)
            if _cached(cache, "file.read", read_args):
                stale.append(alias)
        if stale:
            return False, "stale after alias write: %s" % ",".join(stale)
        return True, "aliases invalidated: %s" % ",".join(aliases)

    return fn


def c_known_write_control():
    def fn():
        cache = LoopCache()
        read_args = {"path": "a.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "file.read a.py not cached (setup)"
        _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "file.write {path: a.py} left cached read stale"
        return True, "file.write {path: a.py} invalidated cached read"

    return fn


def c_failed_write():
    def fn():
        cache = LoopCache()
        read_args = {"path": "e.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "file.read e.py not cached (setup)"
        _invalidate(cache, "file.write", {"path": "e.py"}, _ToolResult(status="error"))
        if _cached(cache, "file.read", read_args):
            return False, "failed file.write left cached read stale"
        return True, "failed file.write still invalidated cached read"

    return fn


def c_no_effect_status():
    def fn():
        dropped = []
        for status in ("blocked", "needs_user"):
            cache = LoopCache()
            read_args = {"path": "f.py"}
            _put(cache, "file.read", read_args, OK_RESULT)
            _invalidate(cache, "file.write", {"path": "f.py"}, _ToolResult(status=status))
            if not _cached(cache, "file.read", read_args):
                dropped.append(status)
        if dropped:
            return False, "denied write wrongly dropped cache: %s" % ",".join(dropped)
        return True, "blocked+needs_user kept cache"

    return fn


def c_dir_neighbor():
    def fn():
        cache = LoopCache()
        read_args = {"path": "proj"}
        _put(cache, "file.list_dir", read_args, OK_RESULT)
        if not _cached(cache, "file.list_dir", read_args):
            return False, "file.list_dir proj not cached (setup)"
        _invalidate(cache, "file.write", {"path": "proj/new.py"}, OK_RESULT)
        if _cached(cache, "file.list_dir", read_args):
            return False, "file.list_dir proj stale after write proj/new.py"
        return True, "file.list_dir proj dropped after write proj/new.py"

    return fn


def c_order_unit():
    def fn():
        cache = LoopCache()
        read_args = {"path": "g.py"}
        new = _ToolResult(output="new")
        _put(cache, "file.read", read_args, _ToolResult(output="old"))
        _invalidate(cache, "file.write", {"path": "g.py"}, OK_RESULT)
        _put(cache, "file.read", read_args, new)
        served = cache.get("file.read", read_args)
        if served is not new:
            return False, "fresh read not served after invalidate-then-put"
        return True, "fresh read served after invalidate-then-put"

    return fn


def c_dispatch_uses_cache():
    dotted, src = _module_source(
        (
            "openminion.modules.brain.loop.tools.dispatch",
            "openminion.modules.brain.loop.tools.iteration.dispatch",
        )
    )
    if src is None:
        return False, "dispatch module not importable"
    ok = "loop_cache.get(" in src
    return ok, "%s consults loop_cache.get=%s" % (dotted.split(".")[-2:], ok)


def c_caller_order():
    dotted, src = _module_source(
        (
            "openminion.modules.brain.loop.tools.iteration.execution",
            "openminion.modules.brain.loop.tools.execution",
        )
    )
    if src is None:
        return False, "execution module not importable"
    positions = [
        src.find(name)
        for name in ("invalidate_for_tool(", "invalidate_for_write(")
        if src.find(name) != -1
    ]
    put_pos = src.find("loop_cache.put(")
    if not positions or put_pos == -1:
        return False, "call site not found (inv=%s put=%s)" % (positions, put_pos)
    ok = min(positions) < put_pos
    return ok, "%s invalidate@%d put@%d order_ok=%s" % (
        dotted.split(".")[-2:],
        min(positions),
        put_pos,
        ok,
    )


def c_installed_not_checkout():
    path = pathlib.Path(CACHE_MOD.__file__).resolve()
    text = str(path)
    in_site = "site-packages" in text or "dist-packages" in text
    no_git = ".git" not in text
    return in_site and no_git, "site-packages=%s no-git=%s path=...%s" % (
        in_site,
        no_git,
        text[-45:],
    )


def c_identity():
    ver = None
    try:
        from importlib.metadata import version

        for dist in ("openminion", "openminion-core"):
            try:
                ver = version(dist)
                break
            except Exception:
                continue
    except Exception:
        ver = None
    if ver is None:
        ver = getattr(CACHE_MOD, "__version__", "unknown")
    new = hasattr(LoopCache, "invalidate_for_tool")
    old = hasattr(LoopCache, "invalidate_for_write")
    if str(ver).startswith("0.1.24"):
        ok = new
    elif str(ver).startswith("0.1.23"):
        ok = old and not new
    else:
        ok = new or old
    return ok, "openminion==%s tool_api=%s write_api=%s" % (ver, new, old)


def c_env_missing():
    return (
        False,
        "needs release artifact provenance, hosted CI logs and live-provider "
        "unrelated-task isolation; not observable from an installed package",
    )


# ----------------------------------------------------------------------- main
def main():
    run(
        "c1",
        "A known file write invalidates a cached pathless read (code.grep), so the grep "
        "result is not served stale after the file changed.",
        c_pathless_read("code.grep", {"pattern": "needle"}),
        bug_specific=True,
    )
    run(
        "c2",
        "A write tool outside the known writer set (exec.run) invalidates cached reads "
        "instead of leaving the loop with stale file content.",
        c_exec_write(),
        bug_specific=True,
    )
    run(
        "c3",
        "A write using the alias path argument name 'filename' invalidates the cached read "
        "of that file.",
        c_alias(["filename"]),
        bug_specific=True,
    )
    run(
        "c4",
        "A write using the alias path argument names 'file_path', 'destination' and "
        "'target' invalidates the cached read of that file.",
        c_alias(["file_path", "destination", "target"]),
        bug_specific=True,
    )
    run(
        "c5",
        "A known file write invalidates a cached pathless read (file.find), so the find "
        "result is not served stale after the file changed.",
        c_pathless_read("file.find", {"pattern": "needle"}),
        bug_specific=True,
    )
    run(
        "c6",
        "A pre-dispatch denial (blocked / needs_user) does not invalidate cached reads, "
        "because such a call never reached the tool.",
        c_no_effect_status(),
        bug_specific=True,
    )
    run(
        "c7",
        "Control: a known file write with the 'path' key invalidates the cached read of "
        "the same file.",
        c_known_write_control(),
    )
    run(
        "c8",
        "A failed (error-status) write still invalidates cached reads, because a failed "
        "call is not proof that nothing changed.",
        c_failed_write(),
    )
    run(
        "c9",
        "A cached directory read (file.list_dir) is invalidated when a file inside that "
        "directory is written.",
        c_dir_neighbor(),
    )
    run(
        "c10",
        "Invalidating before caching the tool's own fresh result keeps the fresh read "
        "available (causal order invalidate-then-put).",
        c_order_unit(),
    )
    run(
        "c11",
        "The installed tool dispatcher consults the per-loop cache for read tool calls.",
        c_dispatch_uses_cache,
    )
    run(
        "c12",
        "The installed tool execution invalidates the cache before caching the tool's own "
        "result (causal order in the real call path).",
        c_caller_order,
    )
    run(
        "c13",
        "The exercised cache implementation comes from the installed openminion "
        "distribution, not a dev/source checkout.",
        c_installed_not_checkout,
    )
    run(
        "c14",
        "The released artifact containing the merge is identified: the installed "
        "openminion version and its LoopCache invalidation API generation agree.",
        c_identity,
    )
    run(
        "c15",
        "Unrelated-task isolation and truthful outcome metadata for the release are "
        "confirmed from release/CI provenance and hosted logs.",
        c_env_missing,
        scope="env-missing",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
