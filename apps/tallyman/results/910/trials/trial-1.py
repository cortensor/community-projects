import importlib, importlib.metadata as md, inspect, json, os, pathlib, pkgutil, re, sys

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

def mod(name):
    return importlib.import_module(name)

def lits(src):
    return sorted(set(re.findall(r'["\']([^"\']{2,60})["\']', src)))

def sig_of(fn):
    try:
        return str(inspect.signature(fn))
    except Exception as exc:
        return f"<nosig {exc}>"

def src_of(fn):
    try:
        return inspect.getsource(fn)
    except Exception:
        return ""

import openminion
BASE = pathlib.Path(openminion.__file__).parent

def search(pattern, roots=("api", "services", "modules", "cli"), limit=12):
    rx = re.compile(pattern)
    hits = []
    for r in roots:
        d = BASE / r
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.py")):
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for i, line in enumerate(txt.splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{p.relative_to(BASE)}:{i}:{line.strip()[:80]}")
                    if len(hits) >= limit:
                        return hits
    return hits

def d1():
    try:
        ver = md.version("openminion")
    except Exception:
        ver = getattr(openminion, "__version__", "?")
    m = mod("openminion.modules.session.approval")
    return f"ver={ver} names={sorted(n for n in dir(m) if not n.startswith('_'))}"
guard("d1", "installed openminion exposes the approval lifecycle module", d1, True)

def d2():
    m = mod("openminion.api.queries.sessions")
    return "append_session_event" + sig_of(m.append_session_event)
guard("d2", "append_session_event signature", d2)

def d3():
    m = mod("openminion.api.queries.sessions")
    return "list_session_events" + sig_of(m.list_session_events)
guard("d3", "list_session_events signature", d3)

def d4():
    m = mod("openminion.api.queries.sessions")
    return "sessions lits=" + str(lits(src_of(m)))
guard("d4", "session store query module literals", d4)

def d5():
    m = mod("openminion.api.operations.approve_pending")
    return "pending" + sig_of(m.handle_list_pending_approvals)
guard("d5", "pending list operation exists", d5)

def d6():
    m = mod("openminion.api.operations.approve_pending")
    return "pending lits=" + str(lits(src_of(m.handle_list_pending_approvals)))
guard("d6", "pending list operation literals", d6)

def d7():
    m = mod("openminion.api.operations.approve_pending")
    fn = getattr(m, "_load_approval_record", None)
    if fn is None:
        return "no _load_approval_record"
    return "load lits=" + str(lits(src_of(fn)))
guard("d7", "approval record loader literals", d7)

def d8():
    m = mod("openminion.api.operations.approve_pending")
    fn = getattr(m, "process_approval_decision", None)
    if fn is None:
        return "no process_approval_decision"
    return "decision lits=" + str(lits(src_of(fn)))
guard("d8", "approval decision operation literals", d8)

def d9():
    m = mod("openminion.modules.session.approval")
    fn = m.build_approval_event_payload
    return "build" + sig_of(fn) + " lits=" + str(lits(src_of(fn)))[:120]
guard("d9", "approval event payload builder", d9)

def d10():
    m = mod("openminion.modules.session.approval")
    return f"rec{sig_of(m.approval_event_record)} exp{sig_of(m.approval_is_expired)}"
guard("d10", "approval record reader and expiry helper", d10)

def d11():
    c = mod("openminion.api.routes.contracts")
    cls = c.APIRouteContext
    info = ""
    try:
        import dataclasses
        info = str([(f.name, f.type, ("REQ" if f.default is dataclasses.MISSING else repr(f.default))) for f in dataclasses.fields(cls)])
    except Exception as exc:
        info = f"<nofields {exc}>"
    return f"ctx{sig_of(cls)} fields={info}"
guard("d11", "route context shape", d11)

def d12():
    return "ctxhits=" + str(search(r"APIRouteContext\(", ("api",)))
guard("d12", "where route context is constructed", d12)

def d13():
    return "reqhits=" + str(search(r"APPROVAL_EVENT_REQUESTED|approval\.requested", ("api", "services", "modules")))
guard("d13", "where approval requested events are produced", d13)

def d14():
    return "appendhits=" + str(search(r"append_session_event", ("api", "services")))
guard("d14", "session event writer call sites", d14)

def d15():
    m = mod("openminion.services.runtime.turn_handle")
    return "TurnHandle" + sig_of(m.TurnHandle.__init__)
guard("d15", "turn handle constructor", d15)

def d16():
    m = mod("openminion.services.runtime.turn_handle")
    th = m.TurnHandle
    return (f"req{sig_of(th.request_approval)} res{sig_of(th.resolve_approval)} "
            f"settle{sig_of(th._settle_pending_approval)}")
guard("d16", "turn handle approval methods", d16)

def d17():
    m = mod("openminion.services.runtime.daemon")
    out = []
    for n in dir(m):
        if n.startswith("_"):
            continue
        obj = getattr(m, n)
        if inspect.isclass(obj):
            out.append(f"{n}{sig_of(obj.__init__)}")
    return " || ".join(out)
guard("d17", "runtime daemon classes", d17)

def d18():
    m = mod("openminion.services.runtime.manager")
    out = []
    for n in dir(m):
        if n.startswith("_"):
            continue
        obj = getattr(m, n)
        if inspect.isclass(obj):
            meths = [x for x in dir(obj) if not x.startswith("_")]
            out.append(f"{n}{sig_of(obj.__init__)} m={meths[:14]}")
    return " || ".join(out)
guard("d18", "runtime manager classes", d18)

def d19():
    import openminion.api.server as s
    names = [m.name for m in pkgutil.iter_modules(s.__path__)]
    extra = [n for n in dir(s) if not n.startswith("_")]
    return f"mods={names} names={extra}"
guard("d19", "api server module surface", d19)

def d20():
    from scripted_provider import ScriptedProvider, configure_openminion
    with ScriptedProvider(reply="pong") as sp:
        cfg = configure_openminion(sp.base_url)
        txt = pathlib.Path(cfg).read_text()
    return f"cfg={cfg} content={txt}"
guard("d20", "scripted provider config layout", d20)

def d21():
    import openminion.modules.session as s
    names = [m.name for m in pkgutil.iter_modules(s.__path__)]
    store = None
    for cand in ("store", "events", "storage"):
        try:
            store = mod(f"openminion.modules.session.{cand}")
            break
        except Exception:
            continue
    extra = ""
    if store is not None:
        extra = " lits=" + str(lits(src_of(store)))[:150]
    return f"sessionmods={names}{extra}"
guard("d21", "session module surface", d21)

def d22():
    from openminion.modules.session.approval import build_approval_event_payload, approval_canonical_event_id
    from openminion.api.queries.sessions import append_session_event, list_session_events
    payload = build_approval_event_payload(
        phase="requested",
        payload={"approval_id": "ap_probe_1", "trace_id": "tr_probe_1", "tool_name": "probe_tool",
                 "consent_preview": "hello", "requested_at": "2026-01-01T00:00:00+00:00",
                 "expires_at": "2099-01-01T00:00:00+00:00"},
        session_id="sess_probe_1", agent_id="agent_probe")
    sig = inspect.signature(append_session_event)
    cands = {"session_id": "sess_probe_1", "event_type": "approval.requested", "type": "approval.requested",
             "payload": payload, "data": payload, "event_id": approval_canonical_event_id("ap_probe_1", "requested"),
             "agent_id": "agent_probe", "trace_id": "tr_probe_1"}
    kwargs = {}
    missing = []
    for name, p in sig.parameters.items():
        if name in cands:
            kwargs[name] = cands[name]
        elif p.default is inspect.Parameter.empty:
            missing.append(name)
    if missing:
        raise TypeError(f"missing {missing}; sig={sig}")
    ev = append_session_event(**kwargs)
    evs = list_session_events("sess_probe_1")
    return f"payload={payload} ev={ev!r} nev={len(evs)} ev0={evs[0]!r}"
guard("d22", "durable approval requested event round trip", d22, True)

print("DONE")
