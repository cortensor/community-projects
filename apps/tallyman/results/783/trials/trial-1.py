#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #783.

The per-loop read cache (modules/brain/loop/tools/cache.py) must not keep
serving stale read results after writes it does not recognise.

Runs against the INSTALLED openminion distribution (never a dev checkout):
  R_PREV = 0.1.23  -> negative control, stale reads are served
  R_FIX  = 0.1.24  -> first release containing merged fix PR #786
"""
from __future__ import annotations

import importlib
import inspect
import json
import pathlib


# --------------------------------------------------------------------------
# load the installed cache module
# --------------------------------------------------------------------------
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


# --------------------------------------------------------------------------
# duck-typed stand-ins for the real tool result envelope
# --------------------------------------------------------------------------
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


def _read_module_source(candidates):
    for dotted in candidates:
        try:
            mod = importlib.import_module(dotted)
        except Exception:
            continue
        try:
            path = pathlib.Path(mod.__file__)
            return dotted, path, path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
    return None, None, None


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------
def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    obs = str(observed).replace("\n", " ")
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


# --------------------------------------------------------------------------
# acceptance checks
# --------------------------------------------------------------------------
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
    has_new = hasattr(LoopCache, "invalidate_for_tool")
    has_old = hasattr(LoopCache, "invalidate_for_write")
    if str(ver).startswith("0.1.24"):
        ok = has_new
    elif str(ver).startswith("0.1.23"):
        ok = has_old and not has_new
    else:
        ok = has_new or has_old
    return ok, "openminion==%s invalidate_for_tool=%s invalidate_for_write=%s" % (
        ver,
        has_new,
        has_old,
    )


def c_installed_not_checkout():
    path = pathlib.Path(CACHE_MOD.__file__).resolve()
    text = str(path)
    in_site = ("site-packages" in text) or ("dist-packages" in text)
    no_git = ".git" not in text
    return in_site and no_git, "%s site-packages=%s no-git-checkout=%s" % (
        path,
        in_site,
        no_git,
    )


def _pathless_read(tool, args, label):
    def fn():
        cache = LoopCache()
        _put(cache, tool, args, OK_RESULT)
        if not _cached(cache, tool, args):
            return False, "setup: %s result was not cached" % label
        _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
        if _cached(cache, tool, args):
            return False, "%s still served after file.write a.py (stale read)" % label
        return True, "%s dropped after file.write a.py" % label

    return fn


def c_exec_write():
    def fn():
        cache = LoopCache()
        read_args = {"path": "c.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "setup: file.read c.py was not cached"
        _invalidate(cache, "exec.run", {"cmd": "echo x > c.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "exec.run write left cached file.read c.py stale"
        return True, "exec.run invalidated cached file.read c.py"

    return fn


def _alias(alias):
    def fn():
        cache = LoopCache()
        read_args = {"path": "d.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "setup: file.read d.py was not cached"
        _invalidate(cache, "file.write", {alias: "d.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "file.write {%s: d.py} did not invalidate cached file.read d.py" % alias
        return True, "file.write {%s: d.py} invalidated cached file.read d.py" % alias

    return fn


def c_known_write_control():
    def fn():
        cache = LoopCache()
        read_args = {"path": "a.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "setup: file.read a.py was not cached"
        _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "file.write {path: a.py} left cached file.read a.py stale"
        return True, "file.write {path: a.py} invalidated cached file.read a.py"

    return fn


def c_failed_write():
    def fn():
        cache = LoopCache()
        read_args = {"path": "e.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        if not _cached(cache, "file.read", read_args):
            return False, "setup: file.read e.py was not cached"
        _invalidate(cache, "file.write", {"path": "e.py"}, _ToolResult(status="error"))
        if _cached(cache, "file.read", read_args):
            return False, "failed file.write left cached file.read e.py stale"
        return True, "failed file.write still invalidated cached file.read e.py"

    return fn


def c_no_effect_status():
    details = []
    ok_all = True
    for status in ("blocked", "needs_user"):
        cache = LoopCache()
        read_args = {"path": "f.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        _invalidate(cache, "file.write", {"path": "f.py"}, _ToolResult(status=status))
        kept = _cached(cache, "file.read", read_args)
        details.append("%s:%s" % (status, "kept" if kept else "dropped"))
        ok_all = ok_all and kept
    return ok_all, "pre-dispatch denials " + ", ".join(details)


def c_dir_neighbor():
    def fn():
        cache = LoopCache()
        read_args = {"path": "proj"}
        _put(cache, "file.list_dir", read_args, OK_RESULT)
        if not _cached(cache, "file.list_dir", read_args):
            return False, "setup: file.list_dir proj was not cached"
        _invalidate(cache, "file.write", {"path": "proj/new.py"}, OK_RESULT)
        if _cached(cache, "file.list_dir", read_args):
            return False, "file.list_dir proj still served after writing proj/new.py"
        return True, "file.list_dir proj dropped after writing proj/new.py"

    return fn


def c_order_unit():
    def fn():
        cache = LoopCache()
        read_args = {"path": "g.py"}
        old = _ToolResult(output="old")
        new = _ToolResult(output="new")
        _put(cache, "file.read", read_args, old)
        _invalidate(cache, "file.write", {"path": "g.py"}, OK_RESULT)
        _put(cache, "file.read", read_args, new)
        served = cache.get("file.read", read_args)
        ok = served is new
        return ok, "after invalidate-then-put the fresh read is served=%s" % (
            getattr(served, "output", None),
        )

    return fn


def c_dispatch_uses_cache():
    dotted, path, src = _read_module_source(
        (
            "openminion.modules.brain.loop.tools.dispatch",
            "openminion.modules.brain.loop.tools.iteration.dispatch",
        )
    )
    if src is None:
        return False, "dispatch module not importable in installed package"
    ok = "loop_cache.get(" in src
    return ok, "%s: dispatch consults loop_cache.get=%s" % (dotted, ok)


def c_caller_order():
    dotted, path, src = _read_module_source(
        (
            "openminion.modules.brain.loop.tools.iteration.execution",
            "openminion.modules.brain.loop.tools.execution",
        )
    )
    if src is None:
        return False, "tool execution module not importable in installed package"
    positions = [
        src.find(name)
        for name in ("invalidate_for_tool(", "invalidate_for_write(")
        if src.find(name) != -1
    ]
    put_pos = src.find("loop_cache.put(")
    if not positions or put_pos == -1:
        return False, "call site not found (invalidate=%s put=%s) in %s" % (
            positions,
            put_pos,
            dotted,
        )
    ok = min(positions) < put_pos
    return ok, "%s: invalidate@%d put@%d (invalidate before put=%s)" % (
        dotted,
        min(positions),
        put_pos,
        ok,
    )


def c_env_missing():
    return (
        False,
        "needs release/CI artifact provenance, hosted logs and live-provider "
        "behaviour (unrelated-task isolation); not observable in an installed-package probe",
    )


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------
def main():
    run(
        "c1",
        "A known file write invalidates a cached pathless read (code.grep), so the "
        "grep result is not served stale after the file changed.",
        _pathless_read("code.grep", {"pattern": "needle"}, "code.grep"),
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
        "A write using the alias path argument name 'filename' invalidates the cached "
        "read of that file.",
        _alias("filename"),
        bug_specific=True,
    )
    run(
        "c4",
        "A write using the alias path argument name 'file_path' invalidates the cached "
        "read of that file.",
        _alias("file_path"),
        bug_specific=True,
    )
    run(
        "c5",
        "A write using the alias path argument name 'destination' invalidates the cached "
        "read of that file.",
        _alias("destination"),
        bug_specific=True,
    )
    run(
        "c6",
        "A write using the alias path argument name 'target' invalidates the cached read "
        "of that file.",
        _alias("target"),
        bug_specific=False,
    )
    run(
        "c7",
        "Control: a known file write with the 'path' key invalidates the cached read of "
        "the same file.",
        c_known_write_control(),
        bug_specific=False,
    )
    run(
        "c8",
        "A failed (error-status) write still invalidates cached reads, because a failed "
        "call is not proof that nothing changed.",
        c_failed_write(),
        bug_specific=False,
    )
    run(
        "c9",
        "A pre-dispatch denial (blocked / needs_user) does not invalidate cached reads.",
        c_no_effect_status(),
        bug_specific=True,
    )
    run(
        "c10",
        "A cached directory read (file.list_dir) is invalidated when a file inside that "
        "directory is written.",
        c_dir_neighbor(),
        bug_specific=False,
    )
    run(
        "c11",
        "A known file write invalidates a cached pathless read (file.find), so the find "
        "result is not served stale after the file changed.",
        _pathless_read("file.find", {"pattern": "needle"}, "file.find"),
        bug_specific=True,
    )
    run(
        "c12",
        "Invalidating before caching the tool's own fresh result keeps the fresh read "
        "available (causal order invalidate-then-put).",
        c_order_unit(),
        bug_specific=False,
    )
    run(
        "c13",
        "The installed tool dispatcher consults the per-loop cache for read tool calls.",
        c_dispatch_uses_cache,
        bug_specific=False,
    )
    run(
        "c14",
        "The installed tool execution invalidates the cache before caching the tool's own "
        "result (causal order in the real call path).",
        c_caller_order,
        bug_specific=False,
    )
    run(
        "c15",
        "The exercised cache implementation comes from the installed openminion "
        "distribution, not a dev/source checkout.",
        c_installed_not_checkout,
        bug_specific=False,
    )
    run(
        "c16",
        "The released artifact containing the merge is identified: the installed "
        "openminion version and its LoopCache invalidation API generation agree.",
        c_identity,
        bug_specific=False,
    )
    run(
        "c17",
        "Unrelated-task isolation and truthful outcome metadata for the release are "
        "confirmed from release/CI provenance and hosted logs.",
        c_env_missing,
        bug_specific=False,
        scope="env-missing",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
