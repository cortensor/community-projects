#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #941 (R_PREV 0.1.25 vs R_FIX 0.1.26).

Verifies that the published release exposes a `resume` option on Agent.run() /
Agent.run_stream(), forwards it to the gateway routing metadata, keeps an
explicit thread_id in charge, and that a NEW Agent instance on an existing
session_id can continue that session's latest thread instead of starting a
new one.
"""
import inspect
import json
import subprocess
import sys

SESSION = "probe_sess"
STATE = {}


def emit(cid, claim, ok, observed, bug_specific, scope):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "{}: {}".format(type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


def short(value):
    if isinstance(value, str) and len(value) > 8:
        return ".." + value[-8:]
    return str(value)


def main():
    from scripted_provider import ScriptedProvider, configure_openminion

    with ScriptedProvider(reply="pong") as sp:
        cfg = configure_openminion(sp.base_url)
        from openminion import Agent

        def agent():
            return Agent(name="probe", session_id=SESSION, config_path=cfg)

        def safe_turn(msg, resume=None, thread_id=None):
            """One model-backed turn; never raises. Returns (thread_id, error)."""
            kwargs = {"timeout_seconds": 90}
            if resume is not None:
                kwargs["resume"] = resume
            if thread_id is not None:
                kwargs["thread_id"] = thread_id
            try:
                with agent() as a:
                    result = a.run(msg, **kwargs)
                return getattr(result, "thread_id", None), None
            except Exception as exc:  # noqa: BLE001
                return None, "{}: {}".format(type(exc).__name__, exc)

        # ---------------- API surface (no model call) ----------------------
        def c1():
            p = inspect.signature(Agent.run).parameters.get("resume")
            if p is None:
                return False, "Agent.run has no 'resume' parameter"
            ok = p.default is False and p.kind == inspect.Parameter.KEYWORD_ONLY
            return ok, "Agent.run resume default={!r} {}".format(p.default, p.kind)

        def c2():
            p = inspect.signature(Agent.run_stream).parameters.get("resume")
            if p is None:
                return False, "Agent.run_stream has no 'resume' parameter"
            ok = p.default is False and p.kind == inspect.Parameter.KEYWORD_ONLY
            return ok, "Agent.run_stream resume default={!r} {}".format(p.default, p.kind)

        def c3():
            try:
                inspect.signature(Agent.run).bind(object(), "msg", resume=True)
                inspect.signature(Agent.run_stream).bind(object(), "msg", resume=True)
            except TypeError as exc:
                return False, "call binding rejected resume=True: {}".format(exc)
            return True, "run() and run_stream() accept resume=True as a call argument"

        def c4():
            payload = agent()._build_payload("hello", session_id=SESSION, resume=True)
            md = payload.get("inbound_metadata") or {}
            val = md.get("resume")
            ok = val is not None and str(val).strip().lower() in ("true", "1")
            return ok, "inbound_metadata={}".format(md)

        def c5():
            payload = agent()._build_payload("hello", session_id=SESSION,
                                             thread_id="tid-abc", resume=True)
            md = payload.get("inbound_metadata") or {}
            ok = md.get("thread_id") == "tid-abc"
            return ok, "inbound_metadata={}".format(md)

        def c6():
            src = inspect.getsource(Agent.run_stream)
            ok = "resume=resume" in src
            return ok, "run_stream forwards resume into the payload path={}".format(ok)

        def c10():
            doc = inspect.getdoc(Agent.run) or ""
            ok = ("resume" in doc) and ("thread_id" in doc)
            return ok, "doc mentions resume={} thread_id={}".format(
                "resume" in doc, "thread_id" in doc)

        def c11():
            proc = subprocess.run([sys.executable, "-m", "openminion", "run", "--help"],
                                  capture_output=True, text=True, timeout=180)
            out = (proc.stdout or "") + (proc.stderr or "")
            ok = "--resume" in out
            return ok, "rc={} help documents --resume={}".format(proc.returncode, ok)

        check("c1", "Agent.run() exposes a keyword-only 'resume' option defaulting to False",
              c1, True)
        check("c2", "Agent.run_stream() exposes a keyword-only 'resume' option defaulting to False",
              c2, True)
        check("c3", "Agent.run() and Agent.run_stream() accept resume=True as a call argument",
              c3, True)
        check("c4", "resume=True reaches the gateway routing as inbound_metadata['resume'] in the run payload",
              c4, True)
        check("c5", "An explicit thread_id is still forwarded in inbound_metadata when resume=True, so explicit thread_id precedence is not lost",
              c5, True)
        check("c6", "Agent.run_stream() forwards its resume option into the payload path",
              c6, True)
        check("c10", "The published Agent.run() documentation states the resume=True option and that an explicit thread_id wins",
              c10, True)
        check("c11", "CLI parity holds in the published package: 'openminion run --help' documents the --resume flag",
              c11, False)

        # ---------------- model-backed routing (4 turns) --------------------
        first, e1 = safe_turn("Remember: the staging database is orchid_staging.")
        fresh, e3 = safe_turn("Second turn, no resume requested.")
        mark = len(sp.requests)
        resumed, e2 = safe_turn("What is the staging database named?", resume=True)
        STATE["resume_requests"] = list(sp.requests[mark:])
        explicit, e4 = safe_turn("Third turn with an explicit thread.", resume=True,
                                 thread_id=first or fresh)
        STATE.update(first=first, first_err=e1, fresh=fresh, fresh_err=e3,
                     resumed=resumed, resume_err=e2, explicit=explicit, explicit_err=e4)

        def c7():
            err = STATE.get("resume_err")
            if err:
                return False, "resumed turn failed on this release: {}".format(err)
            first, fresh, resumed = STATE["first"], STATE["fresh"], STATE["resumed"]
            ok = bool(resumed) and resumed in (first, fresh)
            return ok, "resumed turn landed on thread={} existing threads={}/{} joined_existing={}".format(
                short(resumed), short(first), short(fresh), ok)

        def c8():
            err = STATE.get("resume_err")
            if err:
                return False, "resumed turn failed on this release: {}".format(err)
            first, fresh, resumed = STATE["first"], STATE["fresh"], STATE["resumed"]
            ok = bool(resumed) and resumed == fresh
            return ok, "resume picked the session's latest thread: latest={} resumed={} (oldest={})".format(
                short(fresh), short(resumed), short(first))

        def c9():
            err = STATE.get("explicit_err")
            if err:
                return False, "explicit-thread turn failed on this release: {}".format(err)
            first, fresh, explicit = STATE["first"], STATE["fresh"], STATE["explicit"]
            ok = bool(explicit) and explicit == first and explicit != fresh
            return ok, "explicit thread_id={} landed={} session newest was {}".format(
                short(first), short(explicit), short(fresh))

        def c12():
            err = STATE.get("resume_err")
            if err:
                return False, "resumed turn failed on this release: {}".format(err)
            bodies = STATE.get("resume_requests") or []
            dumps = [json.dumps(b, default=str) for b in bodies]
            if not dumps:
                return False, "no chat/completions request captured for the resumed turn"
            literal = any("orchid_staging" in d for d in dumps)
            return literal, "resumed requests={} earlier turn text present={}".format(
                len(dumps), literal)

        check("c7", "With resume=True a NEW Agent instance on an existing session_id joins a thread that already exists in that session instead of starting a new one",
              c7, True, "provider-scripted")
        check("c8", "resume=True continues the session's latest resolved thread, as the published docstring promises",
              c8, True, "provider-scripted")
        check("c9", "With an explicit thread_id plus resume=True the turn lands on the explicitly requested thread, not on the session's newest thread",
              c9, True, "provider-scripted")
        check("c12", "After resuming, the model request for the new turn carries the earlier turn's user text, so the model can see the first turn",
              c12, True, "provider-scripted")
        emit("c13",
             "Repo-level gates of the acceptance note (7 SDK resume controls, CLI documentation validation over 104 documents, repo-wide Ruff check/format, make lint, critical-path 561 passed / 4 skipped, 18 exact-head hosted checks) are verified in the source checkout and hosted CI",
             False,
             "env-missing: needs the openminion git checkout and hosted CI; this venv holds only the published wheel",
             False, "env-missing")
    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("CHECK " + json.dumps({"id": "c0", "claim": "probe script executed",
                                     "pass": False,
                                     "observed": "{}: {}".format(type(exc).__name__, exc),
                                     "bug_specific": False, "scope": "here"}), flush=True)
        print("DONE", flush=True)
