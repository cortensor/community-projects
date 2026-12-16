import importlib, inspect, json, os, pathlib, re, sys, types

import openminion
BASE = pathlib.Path(openminion.__file__).parent

CFG = None
AGENT = "agent_probe"
SID = "sess_probe_a"
TRACE = "tr_probe_a"
AID = "ap_probe_a"
STATE = {}


def emit(cid, claim, obs, ok=True, bug_specific=False, scope="here"):
    obs = re.sub(r"\s+", " ", str(obs))[:300]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                "observed": obs, "bug_specific": bool(bug_specific),
                                "scope": scope}), flush=True)


def guard(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        emit(cid, claim, fn(), True, bug_specific, scope)
    except Exception as exc:
        emit(cid, claim, f"ERR {type(exc).__name__}: {exc}", False, bug_specific, scope)


def mod(n):
    return importlib.import_module(n)


def pnames(fn):
    try:
        return [p for p in inspect.signature(fn).parameters]
    except Exception:
        return ["?"]


def call_with(fn, cand):
    sig = inspect.signature(fn)
    kw = {}
    for name, p in sig.parameters.items():
        if name in cand:
            kw[name] = cand[name]
        elif p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            if name == "config_path":
                kw[name] = CFG
            else:
                raise TypeError("required:" + name)
    return fn(**kw)


def jdump(o, n=120):
    try:
        return json.dumps(o, default=str)[:n]
    except Exception:
        return str(o)[:n]


def setup_runtime():
    rt = None
    try:
        from openminion.api import APIRuntime
        rt = APIRuntime.from_config_path(CFG)
        STATE["rt"] = rt
    except Exception as exc:
        STATE["rt_err"] = f"{type(exc).__name__}:{exc}"
    return rt


def d1():
    rt = setup_runtime()
    sess = mod("openminion.api.queries.sessions")
    created = None
    for modname in ("openminion.api.queries.sessions", "openminion.api.operations.sessions"):
        try:
            m = mod(modname)
        except Exception:
            continue
        for n in sorted(dir(m)):
            if n.startswith("_"):
                continue
            fn = getattr(m, n, None)
            if not callable(fn) or not any(k in n.lower() for k in ("create", "ensure", "open", "start", "new", "register")):
                continue
            try:
                res = call_with(fn, {"config_path": CFG, "session_id": SID, "agent_id": AGENT,
                                     "runtime": rt, "title": "probe", "name": "probe"})
                created = f"{n}->{jdump(res, 30)}"
                break
            except Exception:
                continue
        if created:
            break
    STATE["created"] = created
    am = mod("openminion.modules.session.approval")
    payload = am.build_approval_event_payload(
        phase="requested",
        payload={"approval_id": AID, "trace_id": TRACE, "tool_name": "probe_tool",
                 "consent_preview": "preview", "requested_at": "2026-01-01T00:00:00+00:00",
                 "expires_at": "2099-01-01T00:00:00+00:00"},
        session_id=SID, agent_id=AGENT)
    STATE["payload"] = payload
    writer = "?"
    try:
        store = getattr(rt, "sessions", None)
        am.append_approval_event(store, session_id=SID, phase="requested", payload=payload,
                                 agent_id=AGENT, live=None)
        writer = "append_approval_event"
    except Exception as exc:
        writer = f"aae_err:{type(exc).__name__}"
        call_with(sess.append_session_event, {"config_path": CFG, "session_id": SID,
                                              "event_type": am.APPROVAL_EVENT_REQUESTED,
                                              "payload": payload, "runtime": rt})
        writer = "append_session_event"
    evs = call_with(sess.list_session_events, {"config_path": CFG, "session_id": SID,
                                                "runtime": rt, "limit": 100})
    STATE["events"] = evs
    return f"created={created} wr={writer} nev={len(evs)} e0={jdump(evs[0] if evs else None, 70)}"


guard("d1", "daemon-style approval.requested persists in the session store", d1, True)


def d2():
    ap = mod("openminion.api.operations.approve_pending")
    fn = getattr(ap, "handle_list_pending_approvals", None)
    if fn is None:
        raise AttributeError("no handle_list_pending_approvals")
    ctx = types.SimpleNamespace(config_path=CFG, runtime=STATE.get("rt"))
    res = fn(ctx, query=f"session_id={SID}")
    payload = getattr(res, "payload", None)
    STATE["pending"] = payload
    keys = sorted(payload.keys()) if isinstance(payload, dict) else type(payload).__name__
    return f"status={getattr(res, 'status', None)} keys={keys} {jdump(payload, 100)}"


guard("d2", "GET /v1/approvals/pending lists unresolved durable approvals", d2, True)


def d3():
    ap = mod("openminion.api.operations.approve_pending")
    body = {"approval_id": AID, "session_id": SID, "trace_id": TRACE, "decision": "allow_once"}
    res = ap.process_approval_decision(config_path=CFG, runtime=STATE.get("rt"), body=body)
    STATE["decision"] = res
    return jdump(res, 150)


guard("d3", "durable-only approval decision grants nothing", d3, True)


def d4():
    p = BASE / "services/runtime/daemon.py"
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    i = next((k for k, l in enumerate(lines) if "_approval_callback" in l), None)
    if i is None:
        return "no _approval_callback"
    return " | ".join(l.strip()[:44] for l in lines[i:i + 16] if l.strip())


guard("d4", "daemon creates approval requests through the turn handle", d4)


def d5():
    th = mod("openminion.services.runtime.turn_handle").TurnHandle
    return (f"init={pnames(th.__init__)} req={pnames(th.request_approval)} "
            f"res={pnames(th.resolve_approval)} settle={pnames(th._settle_pending_approval)}")


guard("d5", "turn handle live approval API surface", d5)


def d6():
    am = mod("openminion.modules.session.approval")
    sess = mod("openminion.api.queries.sessions")
    lpa = getattr(sess, "list_pending_approvals", None)
    return (f"aae={pnames(am.append_approval_event)} rec={pnames(am.approval_event_record)} "
            f"exp={pnames(am.approval_is_expired)} lpa={pnames(lpa) if lpa else None}")


guard("d6", "approval helper signatures", d6)


def d7():
    hits = []
    for rel in ("modules/session/approval.py", "api/queries/sessions.py",
                "api/operations/approve_pending.py"):
        p = BASE / rel
        if not p.exists():
            continue
        for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"legacy|canonical", l, re.I):
                s = l.strip()
                if s not in hits:
                    hits.append(f"{rel.split('/')[-1]}:{i}:{s[:40]}")
            if len(hits) >= 6:
                break
        if len(hits) >= 6:
            break
    return "hits=" + " ; ".join(hits)


guard("d7", "canonical and legacy approval event reading", d7)


def main():
    global CFG
    from scripted_provider import ScriptedProvider, configure_openminion
    with ScriptedProvider(reply="pong") as sp:
        CFG = configure_openminion(sp.base_url)
        print("CHECK " + json.dumps({"id": "d0", "claim": "probe environment configured",
                                     "pass": True, "observed": f"cfg={os.path.basename(str(CFG))}",
                                     "bug_specific": False, "scope": "provider-scripted"}), flush=True)
    rt = STATE.get("rt")
    for closer in ("close", "shutdown", "stop"):
        fn = getattr(rt, closer, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
            break


main()
print("DONE")
