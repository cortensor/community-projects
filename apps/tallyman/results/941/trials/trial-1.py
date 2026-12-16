#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #941.

Checks that the published release exposes a `resume` option on Agent.run() /
Agent.run_stream() and forwards it to the gateway routing metadata, with
explicit thread_id keeping precedence, and that a NEW Agent instance on an
existing session_id can continue that session's latest thread.
"""
import contextlib
import inspect
import json
import pathlib
import subprocess
import sys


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


def main():
    from scripted_provider import ScriptedProvider, configure_openminion

    sp_cm = ScriptedProvider(reply="pong")
    sp = sp_cm.__enter__()
    try:
        cfg = configure_openminion(sp.base_url)

        from openminion import Agent

        def c1():
            sig = inspect.signature(Agent.run)
            p = sig.parameters.get("resume")
            if p is None:
                return False, "Agent.run has no 'resume' param; params={}".format(list(sig.parameters))
            return (p.default is False), "Agent.run(resume default={!r}, kind={})".format(p.default, p.kind)

        def c2():
            sig = inspect.signature(Agent.run_stream)
            p = sig.parameters.get("resume")
            if p is None:
                return False, "Agent.run_stream has no 'resume' param; params={}".format(list(sig.parameters))
            return (p.default is False), "Agent.run_stream(resume default={!r}, kind={})".format(p.default, p.kind)

        def c3():
            a = Agent(name="probe", session_id="probe_sess", config_path=cfg)
            payload = a._build_payload("hello", session_id="probe_sess", resume=True)
            md = payload.get("inbound_metadata") or {}
            val = md.get("resume")
            ok = val is not None and str(val).strip().lower() in ("true", "1")
            return ok, "inbound_metadata={} session_id={!r}".format(md, payload.get("session_id"))

        def c4():
            a = Agent(name="probe", session_id="probe_sess", config_path=cfg)
            payload = a._build_payload("hello", session_id="probe_sess", thread_id="tid-abc", resume=True)
            md = payload.get("inbound_metadata") or {}
            ok = md.get("thread_id") == "tid-abc"
            return ok, "inbound_metadata={}".format(md)

        def c5():
            with Agent(name="probe", session_id="probe_sess", config_path=cfg) as a:
                r1 = a.run("Remember: the staging database is orchid_staging.", timeout_seconds=90)
            with Agent(name="probe", session_id="probe_sess", config_path=cfg) as b:
                r2 = b.run("What is the staging database named?", resume=True, timeout_seconds=90)
            t1 = getattr(r1, "thread_id", None)
            t2 = getattr(r2, "thread_id", None)
            ok = bool(t1) and t1 == t2
            return ok, "first_thread={} resumed_thread={} model_calls={}".format(t1, t2, len(sp.requests))

        def c6():
            import openminion
            root = pathlib.Path(openminion.__file__).resolve().parent
            mds = sorted(str(p.relative_to(root)) for p in root.rglob("*.md"))
            if not mds:
                return False, "env-missing: published wheel ships 0 markdown documents; " \
                             "repo doc validation (104 documents) needs the source checkout", "env-missing"
            hits = [m for m in mds if "resume" in (root / m).read_text(encoding="utf-8", errors="replace")]
            ok = bool(hits)
            return ok, "md_docs={} mentioning_resume={}".format(len(mds), hits[:5]), "here"

        def c7():
            p = subprocess.run([sys.executable, "-m", "openminion", "run", "--help"],
                               capture_output=True, text=True, timeout=180)
            out = (p.stdout or "") + (p.stderr or "")
            ok = "--resume" in out
            return ok, "rc={} cli_run_help_has_--resume={}".format(p.returncode, "--resume" in out)

        check("c1", "Agent.run() exposes a keyword-only 'resume' option defaulting to False",
              c1, True)
        check("c2", "Agent.run_stream() exposes a keyword-only 'resume' option defaulting to False",
              c2, True)
        check("c3", "resume=True is forwarded to gateway routing as inbound_metadata['resume'] in the run payload",
              c3, True)
        check("c4", "An explicit thread_id is still forwarded in inbound_metadata alongside resume, keeping explicit thread_id precedence",
              c4, True)
        check("c5", "A NEW Agent instance on an existing session_id with resume=True continues that session's latest thread (same thread_id as the first turn)",
              c5, True, "provider-scripted")
        try:
            ok, observed, scope = c6()
        except Exception as exc:  # noqa: BLE001
            ok, observed, scope = False, "{}: {}".format(type(exc).__name__, exc), "env-missing"
        emit("c6", "The documentation follow-up clarifying session_id / resume=True / explicit thread_id contracts ships with the release and mentions resume",
              ok, observed, False, scope)
        check("c7", "The CLI parity surface exists in the published package: 'openminion run --help' documents the --resume flag",
              c7, False)
    finally:
        try:
            sp_cm.__exit__(None, None, None)
        except Exception:
            pass
    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("CHECK " + json.dumps({"id": "c0", "claim": "probe executed", "pass": False,
                                     "observed": "{}: {}".format(type(exc).__name__, exc),
                                     "bug_specific": False, "scope": "here"}), flush=True)
        print("DONE", flush=True)
