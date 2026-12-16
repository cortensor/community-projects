import inspect, json, os, sys

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug_specific, scope)
    except Exception as e:
        emit(cid, claim, False, "EXC %s: %s" % (type(e).__name__, str(e)[:150]), bug_specific, scope)

def f1():
    import openminion
    site = os.path.dirname(os.path.dirname(os.path.__file__))
    site = os.path.dirname(os.path.dirname(openminion.__file__))
    hits = []
    for dp, dn, fns in os.walk(site):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fns:
            if f in ("tool_agent.py", "test_examples.py"):
                hits.append(os.path.join(dp, f))
    return True, "hits=%d %s" % (len(hits), hits[:1])

def f2():
    from openminion import tool
    p = inspect.signature(tool).parameters
    ms = p["min_scope"].default if "min_scope" in p else "?"
    idm = p["idempotent"].default if "idempotent" in p else "?"
    return True, "params=%s min_scope=%s idem=%s" % (list(p), ms, idm)

def f3():
    from openminion import tool
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
    @tool
    def lookup_order(order_id: str) -> str:
        """Look up an order by id."""
        return "ready"
    return True, "bare=%s" % (repr(derive_tool_risk_spec(tool_name="lookup_order", tool=lookup_order))[:100],)

def f4():
    from openminion import tool
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_order(order_id: str) -> str:
        """Look up an order by id."""
        return "ready"
    return True, "decl=%s" % (repr(derive_tool_risk_spec(tool_name="lookup_order", tool=lookup_order))[:100],)

def f5():
    from openminion.modules.policy.runtime.action_policy import build_action_policy_service
    return True, "sig=%s" % (str(inspect.signature(build_action_policy_service))[:110],)

def f6():
    import openminion.modules.policy.runtime.service as SV
    cands = [(n, getattr(SV, n)) for n in dir(SV)
             if inspect.isclass(getattr(SV, n)) and hasattr(getattr(SV, n), "check")]
    if not cands:
        return True, "nocls=%s" % ([n for n in dir(SV) if "Policy" in n],)
    n, c = cands[0]
    return True, "%s.check%s" % (n, str(inspect.signature(c.check))[:80])

def f7():
    from openminion.base.config import OpenMinionConfig
    return True, "cfg=%s" % (str(inspect.signature(OpenMinionConfig))[:110],)

def f8():
    import openminion
    a = openminion.Agent
    return True, "init=%s run=%s" % (str(inspect.signature(a.__init__))[:55],
                                    str(inspect.signature(a.run))[:55])

def f9():
    from openminion.api import APIRuntime
    names = [n for n in dir(APIRuntime) if not n.startswith("_")]
    return True, "api=%s" % ([n for n in names if "policy" in n or "tool" in n or "config" in n][:8],)

run("r1", "does the published distribution ship the sdk tool_agent example", f1)
run("r2", "public @tool decorator parameters and defaults", f2)
run("r3", "risk spec derived for a bare @tool declaration", f3)
run("r4", "risk spec derived for a READ_ONLY idempotent declaration", f4)
run("r5", "action policy service builder signature", f5)
run("r6", "action policy service check signature", f6)
run("r7", "OpenMinionConfig constructor signature", f7)
run("r8", "Agent SDK constructor and run signature", f8)
run("r9", "APIRuntime members relevant to policy and tools", f9)
print("DONE", flush=True)
