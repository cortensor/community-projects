#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #941 (R_PREV 0.1.25 vs R_FIX 0.1.26).

Verifies that the published release exposes a `resume` option on Agent.run() /
Agent.run_stream(), forwards it to the gateway routing metadata, keeps an
explicit thread_id in charge, and that a NEW Agent instance on an existing
session_id can continue that session's latest thread.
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

        def c1():
            params = inspect.signature(Agent.run).parameters
            p = params.get("resume")
            if p is None:
                return False, "no 'resume' parameter on Agent.run"
            ok = p.default is False and p.kind == inspect.Parameter.KEYWORD_ONLY
            return ok, "resume default={!r} {}".format(p.default, p.kind)

        def c2():
            params = inspect.signature(Agent.run_stream).parameters
            p = params.get("resume")
            if p is None:
                return False, "no 'resume' parameter on Agent.run_stream"
            ok = p.default is False and p.kind == inspect.Parameter.KEYWORD_ONLY
            return ok, "resume default={!r} {}".format(p.default, p.kind)

        def c3():
            payload = agent()._build_payload("hello", session_id=SESSION, resume=True)
            md = payload.get("inbound_metadata") or {}
            val = md.get("resume")
            ok = val is not None and str(val).strip().lower() in ("true", "1")
            return ok, "inbound_metadata={}".format(md)

        def c4():
            payload = agent()._build_payload("hello", session_id=SESSION,
                                             thread_id="tid-abc", resume=True)
            md = payload.get("inbound_metadata") or {}
            ok = md.get("thread_id") == "tid-abc"
            return ok, "inbound_metadata={}".format(md)

        def c5():
            t1 = turn("Remember: the staging database is orchid_staging.")
            STATE["A"] = t1
            t2 = turn("What is the staging database named?", resume=True)
            ok = bool(t1) and t1 == t2
            return ok, "first={} resumed={}".format(short(t1), short(t2))

        def c6():
            src = inspect.getsource(Agent.run_stream)
            ok = "resume=resume" in src
            return ok, "run_stream forwards resume={}".format("resume=resume" in src)

        def c7():
            t3 = turn("Third turn, no resume requested.")
            explicit = STATE.get("A") or t3
            t4 = turn("Fourth turn with an explicit thread.", resume=True, thread_id=explicit)
            ok = bool(explicit) and t4 == explicit
            return ok, "latest={} explicit={} landed={}".format(
                short(t3), short(explicit), short(t4))

        def c8():
            doc = inspect.getdoc(Agent.run) or ""
            ok = ("resume" in doc) and ("thread_id" in doc)
            return ok, "doc mentions resume={} thread_id={}".format(
                "resume" in doc, "thread_id" in doc)

        def c9():
            proc = subprocess.run([sys.executable, "-m", "openminion", "run", "--help"],
                                  capture_output=True, text=True, timeout=180)
            out = (proc.stdout or "") + (proc.stderr or "")
            ok = "--resume" in out
            return ok, "rc={} help has --resume={}".format(proc.returncode, "--resume" in out)

        check("c1", "Agent.run() exposes a keyword-only 'resume' option defaulting to False",
              c1, True)
        check("c2", "Agent.run_stream() exposes a keyword-only 'resume' option defaulting to False",
              c2, True)
        check("c3", "resume=True reaches the gateway routing as inbound_metadata['resume'] in the run payload",
              c3, True)
        check("c4", "An explicit thread_id is still forwarded in inbound_metadata when resume=True, so explicit thread_id precedence is not lost",
              c4, True)
        check("c5", "A NEW Agent instance on an existing session_id with resume=True continues that session's latest thread instead of starting a new one",
              c5, True, "provider-scripted")
        check("c6", "Agent.run_stream() forwards its resume option into the payload path",
              c6, True)
        check("c7", "With a newer thread present in the session, thread_id plus resume=True lands on the explicitly requested thread",
              c7, True, "provider-scripted")
        check("c8", "The published Agent.run() documentation states the resume=True option and that an explicit thread_id wins",
              c8, False)
        check("c9", "CLI parity holds in the published package: 'openminion run --help' documents the --resume flag",
              c9, False)
        emit("c10",
             "Repo-level gates of the acceptance note (CLI documentation validation over 104 documents, repo-wide Ruff check/format, make lint, critical-path 561 passed/4 skipped, 18 exact-head hosted checks) are verified in the source checkout and hosted CI",
             False,
             "env-missing: needs the openminion git checkout and hosted CI; this venv only holds the published wheel",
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
