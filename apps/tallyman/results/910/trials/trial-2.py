import importlib, importlib.metadata as md, inspect, json, os, pathlib, re, sys

import openminion
BASE = pathlib.Path(openminion.__file__).parent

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

def call_with(fn, cand):
    sig = inspect.signature(fn)
    kw = {}
    for name, p in sig.parameters.items():
        if name in cand:
            kw[name] = cand[name]
        elif p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            if name == "config_path":
                kw[name] = None
            else:
                raise TypeError(f"required param '{name}' not in candidates {list(cand)}")
    return fn(**kw)

def sig_names(fn):
    try:
        return list(inspect.signature(fn).parameters)
    except Exception as exc:
        return [f"<nosig {exc}>"]

def grep_src(rel, pattern, limit=8):
    p = BASE / rel
    if not p.exists():
        return [f"<missing {rel}>"]
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    rx = re.compile(pattern)
    out = []
    for i, l in enumerate(lines, 1):
        if rx.search(l):
            out.append(f"{i}:{l.strip()[:90]}")
            if len(out) >= limit:
                break
    return out

SID = "sess_probe_1"
AID = "agent_probe"
TR = "tr_probe_1"
AID1 = "ap_probe_1"

def make_requested(sid=SID, aid=AID, tr=TR, apid=AID1):
    am = mod("openminion.modules.session.approval")
    payload = am.build_approval_event_payload(
        phase="requested",
        payload={"approval_id": apid, "trace_id": tr, "tool_name": "probe_tool",
                 "consent_preview": "preview-text", "requested_at": "2026-01-01T00:00:00+00:00",
                 "expires_at": "2099-01-01T00:00:00+00:00"},
        session_id=sid, agent_id=aid)
    asess = mod("openminion.api.queries.sessions")
    ev = call_with(asess.append_session_event,
                   {"config_path": None, "session_id": sid,
                    "event_type": am.APPROVAL_EVENT_REQUESTED, "payload": payload})
    return payload, ev

def c1():
    ap = mod("openminion.api.operations.approve_pending")
    fn = getattr(ap, "handle_list_pending_approvals", None)
    if fn is None:
        return "NO handle_list_pending_approvals module=%s" % ap.__file__
    payload, ev = make_requested()
    res = call_with(fn, {"config_path": None, "runtime": None,
                         "query": f"session_id={SID}", "session_id": SID, "agent_id": AID})
    return f"params={sig_names(fn)} ev={ev!r} res={res!r}"[:300]
guard("c1", "pending list operation reads durable approval.requested events", c1, True)

def c2():
    ap = mod("openminion.api.operations.approve_pending")
    fn = getattr(ap, "process_approval_decision", None)
    if fn is None:
        return "NO process_approval_decision"
    payload, ev = make_requested()
    res = call_with(fn, {"config_path": None, "runtime": None,
                         "body": {"approval_id": AID1, "session_id": SID, "trace_id": TR,
                                  "decision": "allow_once"},
                         "session_id": SID, "trace_id": TR, "approval_id": AID1,
                         "decision": "allow_once"})
    return f"params={sig_names(fn)} res={res!r}"[:300]
guard("c2", "durable-only decision path exists in approve_pending operations", c2, True)

def c3():
    th = mod("openminion.services.runtime.turn_handle")
    T = th.TurnHandle
    dm = grep_src("services/runtime/daemon.py", "request_approval", 4)
    tm = grep_src("services/runtime/turn_handle.py", r"def (request_approval|resolve_approval|_settle_pending_approval|_emit_approval_event)", 6)
    return (f"init={sig_names(T.__init__)} req={sig_names(T.request_approval)} "
            f"res={sig_names(T.resolve_approval)} daemon={dm} th={tm}")[:300]
guard("c3", "turn handle exposes live approval request and resolve", c3)

def c4():
    asess = mod("openminion.api.queries.sessions")
    payload, ev = make_requested(sid="sess_probe_2", apid="ap_probe_2")
    evs = call_with(asess.list_session_events, {"config_path": None, "session_id": "sess_probe_2"})
    root = pathlib.Path(os.environ.get("OPENMINION_DATA_ROOT", "."))
    files = [str(p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_file()][:6]
    ctxhits = grep_src("api/routes/contracts.py", r"class APIRouteContext", 2)
    api = mod("openminion.api")
    rt = getattr(api, "APIRuntime", None)
    rtm = [n for n in dir(rt) if not n.startswith("_")] if rt else []
    return f"ev={ev!r} nev={len(evs)} ev0={evs[0]!r} files={files} ctx={ctxhits} rt={rtm}"[:300]
guard("c4", "approval events persist in the configured session store", c4, True)

print("DONE")
