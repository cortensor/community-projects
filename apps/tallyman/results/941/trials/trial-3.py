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

        def turn(msg, resume=None, thread_id=None):
            kwargs = {"timeout_seconds": 90}
            if resume is not None:
                kwargs["resume"] = resume
            if thread_id is not None:
                kwargs["thread_id"] = thread_id
            with agent() as a:
                result = a.run(msg, **kwargs)
            return getattr(result, "thread_id", None)

        # ---- API surface (no model call) -----------------------------------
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

        # ---- model-backed routing behaviour (4 turns total) ----------------
        first = turn("Remember: the staging database is orchid_staging.")
        STATE["first"] = first
        mark = len(sp.requests)
        resumed = turn("What is the staging database named?", resume=True)
        STATE["resumed"] = resumed
        STATE["resume_requests"] = sp.requests[mark:]
        fresh = turn("Third turn without a resume request.")
        STATE["fresh"] = fresh
        explicit = turn("Fourth turn with an explicit thread.", resume=True,
                        thread_id=first or fresh)
        STATE["explicit"] = explicit

        def c7():
            ok = bool(first) and first == resumed
            return ok, "first={} resumed={} (same thread={})".format(
                short(first), short(resumed), first == resumed)

        def c8():
            ok = bool(first) and bool(fresh) and fresh != first
            return ok, "same session without resume started a new thread: first={} newest={}".format(
                short(first), short(fresh))

        def c9():
            ok = bool(first) and explicit == first and fresh != explicit
            return ok, "explicit thread_id={} landed={} (newest session thread was {})".format(
                short(first), short(explicit), short(fresh))

        def c12():
            bodies = json.dumps(STATE.get("resume_requests") or [], default=str)
            ok = "orchid_staging" in bodies
            return ok, "resumed turn model requests={} carry earlier turn text={}".format(
                len(STATE.get("resume_requests") or []), ok)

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
        check("c7", "A NEW Agent instance on an existing session_id with resume=True continues that session's latest thread instead of starting a new one",
              c7, True, "provider-scripted")
        check("c8", "Without resume the same session starts a new thread, confirming that the resume option is what changes routing",
              c8, False, "provider-scripted")
        check("c9", "With an explicit thread_id plus resume=True the turn lands on the explicitly requested thread, not on the session's newest thread",
              c9, True, "provider-scripted")
        check("c10", "The published Agent.run() documentation states the resume=True option and that an explicit thread_id wins",
              c10, False)
        check("c11", "CLI parity holds in the published package: 'openminion run --help' documents the --resume flag",
              c11, False)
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
